"""All record mutations run within serialized SQLite transactions."""

import time
from datetime import date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models import Audit, History, Processed, Record, Setting
from app.schema import MODULES, Invalid, local_timestamp, next_day, rule

PAGE = 8


def setting(s, key, default=None):
    value = s.get(Setting, key)
    return default if value is None else value.value


def set_setting(s, key, value):
    s.merge(Setting(key=key, value=value))


def claim(s, key, now):
    if s.get(Processed, key):
        return False
    s.add(Processed(key=key, stamp=now))
    return True


def all_of(s, *kinds):
    return s.scalars(
        select(Record).where(Record.kind.in_(kinds)).order_by(Record.id)
    ).all()


def record(s, rid, kind=None, rev=None):
    r = s.get(Record, rid)
    if not r or (kind and r.kind != kind) or (rev is not None and r.rev != rev):
        raise Invalid("Yozuv o‘zgargan yoki o‘chirilgan. Ro‘yxatni qayta oching.")
    return r


def snapshot(r):
    return {"title": r.title, "fields": r.fields, "status": r.status, "extra": r.extra}


def events(s, rid):
    return s.scalars(
        select(History).where(History.record == rid).order_by(History.id)
    ).all()


def add_event(s, rid, key, value, now):
    s.add(History(record=rid, key=key, value=value, stamp=now))


def list_page(s, kind, page, query, filter_by, today):
    rows = list(reversed(all_of(s, kind)))
    if query:
        rows = [
            r
            for r in rows
            if query.casefold() in f"{r.title} {r.fields} #{r.id}".casefold()
        ]
    if filter_by in MODULES[kind].statuses:
        rows = [r for r in rows if r.status == filter_by]
    elif kind == "task" and filter_by in {"today", "tomorrow", "late"}:
        if filter_by == "late":
            rows = [
                r
                for r in rows
                if r.fields[1]
                and r.fields[1] < today.isoformat()
                and r.status in {"todo", "in_progress"}
            ]
        else:
            day = today + timedelta(days=filter_by == "tomorrow")
            rows = [r for r in rows if r.fields[1] == day.isoformat()]
    if kind in {"idea", "note"}:
        rows.sort(key=lambda r: r.fields[2] != "yes")
    page = min(max(page, 0), max(0, (len(rows) - 1) // PAGE))
    return rows[page * PAGE : (page + 1) * PAGE], page, len(rows)


def payment_total(s, rid):
    return sum(r.fields[1] for r in all_of(s, "entry") if r.extra.get("payment") == rid)


def validate(s, kind, title, fields, current, extra, now):
    for field, value in zip(MODULES[kind].fields, fields, strict=True):
        _, typ, _ = rule(field)
        if typ.startswith("@") and value is not None:
            record(s, value, typ[1:])
    if kind == "project" and fields[1] and fields[2] and fields[1] > fields[2]:
        raise Invalid("Muddat boshlanish sanasidan oldin bo‘lishi mumkin emas.")
    if (
        kind == "project"
        and fields[4]
        and any(
            r.fields[4] == fields[4] and r is not current for r in all_of(s, "project")
        )
    ):
        raise Invalid("Bu g‘oya uchun loyiha mavjud.")
    if kind == "budget" and any(
        r.title.casefold() == title.casefold() and r is not current
        for r in all_of(s, "budget")
    ):
        raise Invalid("Bu kategoriya uchun budjet mavjud.")
    if kind == "task" and fields[5] and not fields[1]:
        raise Invalid("Takroriy vazifa uchun muddat kiriting.")
    if kind == "entry":
        typ, amount, source, target = fields[:4]
        if (typ == "transfer" and (target is None or target == source)) or (
            typ != "transfer" and target is not None
        ):
            raise Invalid(
                "Transferga ikki xil hisob kerak. Boshqa amallarda ikkinchi hisob bo‘sh qoladi."
            )
        if extra.get("payment"):
            owner = record(s, extra["payment"])
            expected = (
                "expense"
                if owner.kind == "debt" and owner.fields[0] == "payable"
                else "income"
            )
            total = payment_total(s, owner.id) - (current.fields[1] if current else 0)
            if typ != expected or total + amount > owner.fields[1]:
                raise Invalid("To‘lov turi yoki qoldig‘i mos kelmadi.")
    if kind in {"debt", "order"} and current:
        paid = payment_total(s, current.id)
        if paid > fields[1] or (
            paid and kind == "debt" and fields[0] != current.fields[0]
        ):
            raise Invalid("Bog‘langan to‘lovlarni avval tuzating.")
    if kind == "timer":
        start, end = fields[:2]
        if start > now or (end is not None and not start < end <= now):
            raise Invalid("Vaqt oralig‘i noto‘g‘ri.")
        for other in all_of(s, "timer"):
            if other is current:
                continue
            left, right = other.fields[:2]
            if start < (right if right is not None else float("inf")) and (
                end is None or left < end
            ):
                raise Invalid("Interval boshqa taymer bilan ustma-ust tushdi.")


def save(s, kind, title, fields, now, *, rid=None, rev=None, extra=None, key=None):
    if key and not claim(s, key, now):
        return None
    current = record(s, rid, kind, rev) if rid else None
    metadata = dict(current.extra if current else (extra or {}))
    if kind == "site":
        fields = [fields[0], fields[1] or 5, fields[2] or 2]
        if current and fields[0] != current.fields[0]:
            metadata = {}
            for row in events(s, current.id):
                s.delete(row)
    validate(s, kind, title, fields, current, metadata, now)
    before = snapshot(current) if current else None
    if kind == "reminder" and (not current or current.fields != fields):
        from app.models import Notice

        metadata.pop("due", None)
        metadata.pop("anchor", None)
        if current:
            for notice in s.scalars(
                select(Notice).where(Notice.key.startswith(f"rem:{rid}:"))
            ):
                if notice.state == "pending":
                    notice.state = "canceled"
    if kind == "task" and (not current or current.fields[1] != fields[1]):
        metadata["anchor"] = date.fromisoformat(fields[1]).day if fields[1] else None
    if current:
        current.title, current.fields, current.extra = title, fields, metadata
        current.rev += 1
        if kind == "reminder":
            current.status = "active"
    else:
        states = MODULES[kind].statuses
        current = Record(
            kind=kind,
            title=title,
            fields=fields,
            status=states[0] if states else "",
            extra=metadata,
            created=now,
        )
        s.add(current)
    s.flush()
    if kind == "goal" and (before is None or before["fields"][2] != fields[2]):
        add_event(s, current.id, uuid4().hex, fields[2] or 0, now)
    if kind in {"entry", "debt", "order", "account"}:
        s.add(
            Audit(
                stamp=now,
                record=current.id,
                action="edit" if before else "create",
                before=before,
                after=snapshot(current),
            )
        )
    return current


def erase(s, rid, rev, now):
    r = record(s, rid, rev=rev)
    for other in s.scalars(select(Record).where(Record.id != rid)):
        linked = any(
            rule(field)[1] == f"@{r.kind}" and value == rid
            for field, value in zip(
                MODULES[other.kind].fields, other.fields, strict=True
            )
        )
        if linked or other.extra.get("payment") == rid:
            raise Invalid(
                "Yozuvga boshqa ma’lumotlar bog‘langan. Avval bog‘lanishni olib tashlang."
            )
    if r.kind == "reminder":
        from app.models import Notice

        for notice in s.scalars(
            select(Notice).where(Notice.key.startswith(f"rem:{rid}:"))
        ):
            if notice.state == "pending":
                notice.state = "canceled"
    if r.kind in {"entry", "debt", "order", "account"}:
        s.add(
            Audit(
                stamp=now, record=rid, action="delete", before=snapshot(r), after=None
            )
        )
    s.delete(r)
    return r


def make_payment(s, rid, rev, fields, now, key):
    parent = record(s, rid, rev=rev)
    if parent.kind not in {"debt", "order"} or parent.status == "canceled":
        raise Invalid("Bu yozuv uchun to‘lov mavjud emas.")
    typ = (
        "expense"
        if parent.kind == "debt" and parent.fields[0] == "payable"
        else "income"
    )
    amount, account, day = fields
    if s.get(Processed, key):
        return None
    if payment_total(s, rid) + amount > parent.fields[1]:
        raise Invalid("To‘lov qoldiqdan katta.")
    client = parent.fields[0] if parent.kind == "order" else None
    entry = save(
        s,
        "entry",
        parent.title,
        [typ, amount, account, None, day, "To‘lov", None, client, None],
        now,
        extra={"payment": rid},
        key=key,
    )
    parent.rev += 1
    return entry


def balances(s):
    result = {r.id: r.fields[1] for r in all_of(s, "account")}
    for r in all_of(s, "entry"):
        typ, amount, source, target = r.fields[:4]
        result[source] += amount if typ == "income" else -amount
        if typ == "transfer":
            result[target] += amount
    return result


def progress(s, pid):
    tasks = [
        r for r in all_of(s, "task") if r.fields[3] == pid and r.status != "canceled"
    ]
    return sum(r.status == "done" for r in tasks), len(tasks)


def update_status(s, rid, rev, status, now):
    r = record(s, rid, rev=rev)
    if status not in MODULES[r.kind].statuses:
        raise Invalid("Holat tanlovi noto‘g‘ri.")
    previous = r.status
    r.status, r.rev = status, r.rev + 1
    if r.kind == "task" and status == "done" and previous != "done":
        add_event(s, rid, uuid4().hex, "done", now)
    if r.kind == "reminder" and status in {"done", "canceled"}:
        from app.models import Notice

        for notice in s.scalars(
            select(Notice).where(Notice.key.startswith(f"rem:{rid}:"))
        ):
            if notice.state == "pending":
                notice.state = "canceled"
    return r


def spawn_tasks(s, today, now):
    for task in all_of(s, "task"):
        fields = list(task.fields)
        if (
            not fields[5]
            or not fields[1]
            or task.status == "canceled"
            or task.extra.get("spawned")
        ):
            continue
        day = next_day(date.fromisoformat(fields[1]), fields[5], task.extra["anchor"])
        if day > today:
            continue
        fields[1] = day.isoformat()
        child = save(s, "task", task.title, fields, now, key=f"task:{task.id}:{day}")
        if child:
            child.extra = {"anchor": task.extra["anchor"]}
        task.extra = {**task.extra, "spawned": True}


def checkin(s, rid, rev, day, mode, now):
    r = record(s, rid, "habit", rev)
    if day.isoweekday() not in r.fields[0] or mode not in {"done", "skipped", "undo"}:
        raise Invalid("Bu kunga odat rejalashtirilmagan.")
    key = day.isoformat()
    event = s.scalar(select(History).where(History.record == rid, History.key == key))
    if mode == "undo":
        if event:
            s.delete(event)
    elif event:
        event.value = mode
    else:
        add_event(s, rid, key, mode, now)
    r.rev += 1
    return r


def habit_metrics(s, r, begin, end, today, zone):
    entries = {row.key: row.value for row in events(s, r.id)}
    created = datetime.fromtimestamp(r.created, zone).date()
    left, right = max(begin, created), min(end, today)
    planned = left
    total = done = 0
    while planned <= right:
        if planned.isoweekday() in r.fields[0]:
            total += 1
            done += entries.get(planned.isoformat()) == "done"
        planned += timedelta(days=1)
    cursor, streak = today, 0
    while cursor >= created:
        if cursor.isoweekday() in r.fields[0]:
            value = entries.get(cursor.isoformat())
            if value == "done":
                streak += 1
            elif value is not None or cursor != today:
                break
        cursor -= timedelta(days=1)
    return done, total, streak


def timer_action(s, start, now, key, project=None, task=None):
    if not claim(s, key, now):
        return
    if start:
        save(s, "timer", "Taymer", [now, None, project, task], now)
        return
    active = next((r for r in all_of(s, "timer") if r.fields[1] is None), None)
    if not active:
        raise Invalid("Faol taymer yo‘q.")
    if active.fields[0] == now:
        raise Invalid("Kamida bir soniya kutib, taymerni to‘xtating.")
    save(
        s,
        "timer",
        active.title,
        [active.fields[0], now, *active.fields[2:]],
        now,
        rid=active.id,
        rev=active.rev,
    )


def snooze(s, rid, rev, minutes, now, zone):
    r = record(s, rid, "reminder", rev)
    if minutes not in {10, 30, 60}:
        raise Invalid("Eslatma vaqti noto‘g‘ri.")
    due = now + minutes * 60
    current = r.extra.get("due", r.fields[0])
    if not r.fields[1]:
        r.extra = {**r.extra, "due": due}
        r.status = "active"
    else:
        day = datetime.fromtimestamp(current, zone).date()
        anchor = r.extra.get("anchor", datetime.fromtimestamp(r.fields[0], zone).day)
        r.extra = {**r.extra, "snooze": due, "anchor": anchor}
        if current <= now:
            r.extra = {
                **r.extra,
                "due": local_timestamp(
                    next_day(day, r.fields[1], anchor),
                    datetime.fromtimestamp(r.fields[0], zone).strftime("%H:%M"),
                    zone,
                ),
            }
    r.rev += 1
    return r


def epoch():
    return int(time.time())
