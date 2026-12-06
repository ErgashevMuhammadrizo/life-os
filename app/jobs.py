"""Persistent schedules and bounded delivery over Telegram."""

import asyncio
import logging
from datetime import date, datetime, timedelta

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy import delete, select

from app import monitor, reports, storage
from app.models import History, Notice, Processed, Record
from app.schema import local_timestamp, next_day
from app.services import add_event, all_of, epoch, set_setting, setting, spawn_tasks

LOG = logging.getLogger(__name__)
DEFAULTS = {
    "morning": "08:00",
    "evening": "21:00",
    "weekly": "08:30",
    "monthly": "09:00",
    "backup": "03:00",
    "alert": "08:15",
    "quota": 500,
    "retention": 30,
}


def enqueue(s, key, text, now, expires=0):
    if s.get(Notice, key) is None:
        s.add(Notice(key=key, text=text[:3900], due=now, expires=expires))


def due_reminders(s, day, now, zone):
    for r in all_of(s, "reminder"):
        if r.status != "active":
            continue
        first, repeat = r.fields
        due = r.extra.get("due", first)
        if (snooze := r.extra.get("snooze")) and snooze <= now:
            enqueue(s, f"rem:{r.id}:s{snooze}", f"⏰ Eslatma · {r.title}", now)
            r.extra = {k: v for k, v in r.extra.items() if k != "snooze"}
        if due > now:
            continue
        if repeat:
            anchor_day = datetime.fromtimestamp(first, zone).day
            clock = datetime.fromtimestamp(first, zone).strftime("%H:%M")
            scheduled = datetime.fromtimestamp(due, zone).date()
            if repeat == "daily":
                scheduled = max(scheduled, day - timedelta(days=1))
            elif repeat == "weekly":
                scheduled += timedelta(weeks=max(0, (day - scheduled).days // 7 - 1))
            due = local_timestamp(scheduled, clock, zone)
            following = local_timestamp(
                next_day(scheduled, repeat, anchor_day), clock, zone
            )
            while following <= now:
                due = following
                scheduled = next_day(scheduled, repeat, anchor_day)
                following = local_timestamp(
                    next_day(scheduled, repeat, anchor_day), clock, zone
                )
            r.extra = {**r.extra, "due": following, "anchor": anchor_day}
            for old in s.scalars(
                select(Notice).where(
                    Notice.key.startswith(f"rem:{r.id}:"), Notice.state == "pending"
                )
            ):
                suffix = old.key.rsplit(":", 1)[-1]
                if suffix.isdecimal() and int(suffix) < due:
                    old.state = "canceled"

        else:
            r.status = "done"
        enqueue(s, f"rem:{r.id}:{due}", f"⏰ Eslatma · {r.title}", now)


def schedule(s, now, zone):
    local = datetime.fromtimestamp(now, zone)
    day, clock = local.date(), local.strftime("%H:%M")
    options = setting(s, "options", DEFAULTS)
    spawn_tasks(s, day, now)
    due_reminders(s, day, now, zone)
    for name in ("morning", "evening", "weekly", "monthly"):
        target = options[name]
        if target == "-" or clock < target:
            continue
        if (name == "weekly" and day.weekday() != 0) or (
            name == "monthly" and day.day != 1
        ):
            continue
        if (
            name == "morning"
            and options["evening"] != "-"
            and target < options["evening"] <= clock
        ):
            continue
        key = f"report:{name}:{day}"
        if s.get(Notice, key):
            continue
        if name == "weekly":
            first, last = day - timedelta(days=7), day - timedelta(days=1)
        elif name == "monthly":
            last = day - timedelta(days=1)
            first = last.replace(day=1)
        else:
            first = last = day
        data = reports.summary(s, first, last, now, zone)
        enqueue(
            s,
            f"report:{name}:{day}",
            f"📊 {first:%d.%m.%Y} – {last:%d.%m.%Y}\n" + reports.report_text(data),
            now,
            local_timestamp(day + timedelta(days=1), "00:00", zone),
        )
    for r in all_of(s, "habit"):
        if r.fields[1] and day.isoweekday() in r.fields[0] and clock >= r.fields[1]:
            logged = s.scalar(
                select(History).where(
                    History.record == r.id, History.key == day.isoformat()
                )
            )
            if not logged:
                enqueue(
                    s,
                    f"habit:{r.id}:{day}",
                    f"🔥 Odat · {r.title}",
                    now,
                    local_timestamp(day + timedelta(days=1), "00:00", zone),
                )
    if options["alert"] != "-" and clock >= options["alert"]:
        for r in all_of(
            s, "task", "client", "renew", "order", "debt", "project", "mile"
        ):
            if r.status in {"done", "canceled", "lost", "archived", "paused"}:
                continue
            key = {
                "task": 1,
                "client": 3,
                "renew": 2,
                "order": 2,
                "debt": 2,
                "project": 2,
                "mile": 1,
            }[r.kind]
            if not r.fields[key]:
                continue
            delta = (date.fromisoformat(r.fields[key]) - day).days
            if delta in ({7, 3, 1, 0} if r.kind == "renew" else {0}):
                enqueue(
                    s,
                    f"alert:{r.id}:{day}",
                    f"📅 {r.title} · muddatgacha {delta} kun",
                    now,
                    local_timestamp(day + timedelta(days=1), "00:00", zone),
                )
        for budget in all_of(s, "budget"):
            spent = sum(
                r.fields[1]
                for r in all_of(s, "entry")
                if r.fields[0] == "expense"
                and r.fields[4][:7] == day.isoformat()[:7]
                and r.fields[4] <= day.isoformat()
                and (r.fields[5] or "Boshqa").casefold() == budget.title.casefold()
            )
            if spent >= budget.fields[0]:
                enqueue(
                    s,
                    f"budget:{budget.id}:{day:%Y-%m}",
                    f"💰 {budget.title}: budjet limiti yetdi ({reports.money(spent)}).",
                    now,
                )
    set_setting(s, "heartbeat", now)
    s.execute(
        delete(History).where(
            History.key.startswith("check:"),
            History.stamp < now - options["retention"] * 86400,
        )
    )
    s.execute(delete(Processed).where(Processed.stamp < now - 14 * 86400))
    s.execute(
        delete(Notice).where(Notice.state != "pending", Notice.due < now - 120 * 86400)
    )
    return (
        options["backup"] != "-"
        and clock >= options["backup"]
        and setting(s, "backup_day") != day.isoformat()
    )


def sites(s, now):
    return [
        (r.id, r.rev, r.fields[0])
        for r in all_of(s, "site")
        if now - r.extra.get("checked", 0) >= r.fields[1] * 60
    ][:12]


def site_result(s, rid, rev, result, now):
    r = s.get(Record, rid)
    if not r or r.rev != rev or r.kind != "site":
        return
    ok, status, ms = result
    state = dict(r.extra)
    failed = 0 if ok else state.get("failed", 0) + 1
    was_down = state.get("down", False)
    down = not ok and (was_down or failed >= (r.fields[2] or 2))
    if down != was_down:
        add_event(s, rid, f"incident:{now}", {"down": down}, now)
        last = state.get("last_alert", 0)
        if not down or now - last >= 900:
            enqueue(
                s,
                f"site:{rid}:{now}",
                f"{'🔴 Ishlamayapti' if down else '🟢 Tiklandi'} · {r.title}",
                now,
            )
            state["last_alert"] = now
    state.update(checked=now, failed=failed, down=down, status=status, ms=ms)
    r.extra = state
    add_event(s, rid, f"check:{now}", {"ok": ok, "status": status, "ms": ms}, now)


def pending(s, now):
    return s.scalars(
        select(Notice)
        .where(Notice.state == "pending", Notice.due <= now)
        .order_by(Notice.due)
        .limit(12)
    ).all()


def delivery(s, key, state, delay, now):
    row = s.get(Notice, key)
    if row is None or row.state != "pending":
        return
    row.attempts += 1
    row.state = "failed" if state == "pending" and row.attempts >= 6 else state
    row.due = now + delay


class Jobs:
    def __init__(self, cfg, db, bot, lock):
        self.cfg, self.db, self.bot, self.lock = cfg, db, bot, lock
        self.last_backup_attempt = 0
        self.monitor_limit = asyncio.Semaphore(3)

    async def tick(self):
        now = epoch()
        if (
            await self.db.run(schedule, now, self.cfg.zone, write=True)
            and now - self.last_backup_attempt >= 3600
        ):
            self.last_backup_attempt = now
            try:
                async with self.lock:
                    await asyncio.to_thread(storage.make_backup, self.cfg)
                    await asyncio.to_thread(storage.prune, self.cfg)
                await self.db.run(
                    set_setting,
                    "backup_day",
                    datetime.fromtimestamp(now, self.cfg.zone).date().isoformat(),
                    write=True,
                )
            except Exception as exc:
                LOG.error("Backup xatosi (%s)", type(exc).__name__)
                await self.db.run(
                    enqueue,
                    f"backup-error:{now // 86400}",
                    "⚠️ Backup yaratilmadi. Disk va fayllarni tekshiring.",
                    now,
                    write=True,
                )
        for notice in await self.db.run(pending, now):
            if notice.expires and notice.expires <= now:
                await self.db.run(delivery, notice.key, "expired", 0, now, write=True)
                continue
            delay = 0
            try:
                await self.bot.send_message(self.cfg.admin, notice.text)
                state = "sent"
            except TelegramRetryAfter as exc:
                state, delay = "pending", max(1, exc.retry_after)
            except TelegramForbiddenError:
                state = "failed"
            except Exception as exc:
                LOG.warning("Eslatma jo‘natish xatosi (%s)", type(exc).__name__)
                state, delay = "pending", min(3600, 30 * 2**notice.attempts)
            await self.db.run(delivery, notice.key, state, delay, epoch(), write=True)
            if delay and state == "pending":
                break

    async def monitoring(self):
        async def one(rid, rev, url):
            async with self.monitor_limit:
                result = await monitor.check(url)
                await self.db.run(site_result, rid, rev, result, epoch(), write=True)

        await asyncio.gather(*(one(*row) for row in await self.db.run(sites, epoch())))


def dashboard(s, now, zone):
    day = datetime.fromtimestamp(now, zone).date()
    data = reports.summary(s, day, day, now, zone)
    done, total = data["task_progress"]
    habits, planned = data["habit"]
    sites_total = len(all_of(s, "site"))
    scheduled = []
    for r in all_of(s, "reminder"):
        if r.status == "active":
            times = [r.extra.get("due", r.fields[0])]
            if r.extra.get("snooze"):
                times.append(r.extra["snooze"])
            scheduled.append((min(times), r.title))
    upcoming = "Yo‘q"
    if scheduled:
        ts, name = min(scheduled)
        upcoming = f"{datetime.fromtimestamp(ts, zone):%d.%m %H:%M} · {name}"
    active = sum(r.status == "active" for r in all_of(s, "project"))
    return "\n".join(
        [
            f"Salom! LIFE OS · {day:%d.%m.%Y}",
            "",
            f"📋 Bugun {done}/{total} · Kechikkan {data['late']}",
            f"🚀 Faol loyihalar {active}",
            f"💰 +{reports.money(data['income'])} / −{reports.money(data['expense'])}",
            f"🔥 Bugungi odatlar {habits}/{planned}",
            f"⏰ Keyingi eslatma: {upcoming}",
            f"🖥 Monitoring: {sites_total} manzil · {data['monitor'][2]} uzilish",
            "",
            "Davom etish uchun bo‘limni tanlang.",
        ]
    )
