"""Telegram entry points, inline navigation and expiring input drafts."""

import asyncio
import io
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape
from itertools import batched
from secrets import token_hex

from aiogram import Bot, Dispatcher, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from app import reports, services as svc, storage
from app.jobs import DEFAULTS, dashboard
from app.schema import MODULES, Invalid, display, parse_form, parse_value, rule, sample
from app.security import OutboundGuard, install_inbound

MENU = [
    ("📋 Vazifalar", "l task"),
    ("🚀 Loyihalar", "g project"),
    ("💰 Moliya", "g finance"),
    ("👥 Mijozlar", "g client"),
    ("🎯 Maqsadlar", "l goal"),
    ("🔥 Odatlar", "l habit"),
    ("🖥 Monitoring", "g monitor"),
    ("⏰ Eslatmalar", "l reminder"),
    ("💡 G‘oyalar", "l idea"),
    ("📝 Qaydlar", "l note"),
    ("📁 Fayllar", "l file"),
    ("⏱ Vaqt", "l timer"),
    ("📊 Hisobotlar", "reports"),
    ("⚙️ Sozlamalar", "settings"),
]
GROUPS = {
    "project": ("Loyihalar", ("project", "bug", "mile")),
    "client": ("Mijozlar", ("client", "order")),
    "finance": ("Moliya", ("account", "entry", "debt", "saving", "budget")),
    "monitor": ("Monitoring", ("site", "renew")),
}
STATUS = {
    "todo": "Rejada",
    "in_progress": "Jarayonda",
    "done": "Bajarildi",
    "canceled": "Bekor",
    "active": "Faol",
    "paused": "Pauza",
    "archived": "Arxiv",
    "open": "Ochiq",
    "fixed": "Tuzatildi",
    "closed": "Yopildi",
    "lead": "Yangi aloqa",
    "contacted": "Aloqa qilindi",
    "negotiation": "Muzokara",
    "won": "Kelishildi",
    "lost": "Yakunlanmadi",
    "new": "Yangi",
    "idea": "G‘oya",
    "planned": "Rejalangan",
    "today": "Bugun",
    "tomorrow": "Ertaga",
    "late": "Kechikkan",
}
HOME = [("🏠 Bosh menyu", "home")]


@dataclass
class Draft:
    action: str
    args: list
    expires: int


def text_chunks(value):
    current = ""
    for char in value:
        encoded = escape(char)
        if len(current) + len(encoded) > 3900:
            yield current
            current = ""
        current += encoded
    yield current or "·"


class Interface:
    def __init__(self, cfg, db, lock):
        self.cfg, self.db, self.lock = cfg, db, lock
        self.draft = None
        self.views = {}
        self.filters = {}
        self.queries = {}

    def today(self):
        return datetime.now(self.cfg.zone).date()

    async def report_files(self, msg, data, start, end, fmt):
        if fmt == "csv":
            payload = await asyncio.to_thread(reports.csv_bytes, data)
        else:
            payload = await asyncio.to_thread(reports.graph, data, start, end)
        await msg.answer_document(
            BufferedInputFile(payload, f"LIFE-OS-{start}-{end}.{fmt}")
        )

    def begin(self, action, *args):
        self.draft = Draft(action, list(args), svc.epoch() + 900)

    async def render(self, message, body, rows, *, edit=False):
        token = token_hex(5)
        choices = {}
        menu = []
        for row in rows:
            buttons = []
            for title, action in row:
                key = f"{token}:{len(choices)}"
                choices[key] = action
                buttons.append(InlineKeyboardButton(text=title[:60], callback_data=key))
            menu.append(buttons)
        keyboard = InlineKeyboardMarkup(inline_keyboard=menu)
        chunks = list(text_chunks(body))
        for chunk in chunks[:-1]:
            await message.answer(chunk, parse_mode="HTML")
        result = None
        if edit and len(chunks) == 1:
            try:
                result = await message.edit_text(
                    chunks[-1], parse_mode="HTML", reply_markup=keyboard
                )
            except TelegramBadRequest:
                result = None
        if not result:
            result = await message.answer(
                chunks[-1], parse_mode="HTML", reply_markup=keyboard
            )
        if edit:
            self.views.pop(message.message_id, None)
        self.views[result.message_id] = choices
        if len(self.views) > 32:
            self.views.pop(next(iter(self.views)))

    async def home(self, msg, edit=False):
        body = await self.db.run(dashboard, svc.epoch(), self.cfg.zone)
        await self.render(msg, body, batched(MENU, 2), edit=edit)

    async def listing(self, msg, kind, page=0, edit=False):
        module = MODULES[kind]
        rows, page, total = await self.db.run(
            svc.list_page,
            kind,
            page,
            self.queries.get(kind),
            self.filters.get(kind),
            self.today(),
        )
        body = f"{module.title} · {total} ta\n"
        if self.queries.get(kind):
            body += f"Qidiruv: {self.queries[kind]}\n"
        if self.filters.get(kind):
            body += f"Filtr: {STATUS.get(self.filters[kind], self.filters[kind])}\n"
        body += "\n" + (
            "Ko‘rish uchun yozuvni tanlang." if rows else "Bu ro‘yxat hozir bo‘sh."
        )
        buttons = [[(f"#{r.id} · {r.title}", f"v {kind} {r.id}")] for r in rows]
        nav = []
        if page:
            nav.append(("◀ Oldingi", f"l {kind} {page - 1}"))
        if (page + 1) * svc.PAGE < total:
            nav.append(("Keyingi ▶", f"l {kind} {page + 1}"))
        if nav:
            buttons.append(nav)
        if kind == "file":
            buttons.append([("📎 Yuklash", "upload")])
        elif kind == "timer":
            buttons.append(
                [("▶ Boshlash", "timer start"), ("⏹ To‘xtatish", "timer stop")]
            )
            buttons.append([("＋ Qo‘lda kiritish", f"new {kind}")])
        else:
            buttons.append([("＋ Qo‘shish", f"new {kind}")])
        buttons.append(
            [("🔎 Qidiruv", f"search {kind}"), ("Filtr / tozalash", f"filters {kind}")]
        )
        parent = next((g for g, (_, kinds) in GROUPS.items() if kind in kinds), None)
        buttons.append(([("‹ Bo‘lim", f"g {parent}")] if parent else []) + HOME)
        await self.render(msg, body, buttons, edit=edit)

    def info(self, s, kind, rid):
        r = svc.record(s, rid, kind)
        fields = r.fields
        extra = []
        if kind == "account":
            extra.append(f"Balans · {reports.money(svc.balances(s)[rid])}")
        if kind in {"order", "debt"}:
            paid = svc.payment_total(s, rid)
            left = fields[1] - paid
            extra += [
                f"To‘langan · {reports.money(paid)}",
                f"Qoldiq · {reports.money(left)}",
                "Yopilgan" if left == 0 else "Ochiq",
            ]
        if kind == "project":
            done, total = svc.progress(s, rid)
            extra.append(
                f"Jarayon · {done * 100 // total if total else 0}% ({done}/{total})"
            )
            relations = {"task": 3, "entry": 6, "bug": 0, "mile": 0}
            for typ, index in relations.items():
                matches = [
                    f"#{item.id} {item.title[:50]}"
                    for item in svc.all_of(s, typ)
                    if item.fields[index] == rid
                ]
                if matches:
                    extra.append(f"{MODULES[typ].title}: " + ", ".join(matches[:8]))
        if kind == "client":
            for typ, index in (("order", 0), ("entry", 7), ("project", 3)):
                matches = [
                    f"#{item.id} {item.title[:55]}"
                    for item in svc.all_of(s, typ)
                    if item.fields[index] == rid
                ]
                if matches:
                    extra.append(f"{MODULES[typ].title}: " + ", ".join(matches[:8]))
        if kind in {"goal", "saving"}:
            target, current = (fields[0], fields[2]) if kind == "goal" else fields[:2]
            extra.append(f"Jarayon · {(current or 0) * 100 // target}%")
            if kind == "goal":
                extra.extend(
                    f"{datetime.fromtimestamp(ev.stamp, self.cfg.zone):%d.%m %H:%M} · {ev.value} {fields[1]}"
                    for ev in svc.events(s, rid)[-6:]
                )
        if kind == "habit":
            today = self.today()
            begin = today - timedelta(days=today.weekday())
            week, planned, streak = svc.habit_metrics(
                s, r, begin, today, today, self.cfg.zone
            )
            month, month_total, _ = svc.habit_metrics(
                s, r, today.replace(day=1), today, today, self.cfg.zone
            )
            extra += [
                f"Hafta · {week}/{planned} · Oy {month}/{month_total}",
                f"Ketma-ket · {streak}",
            ]
            last = {ev.key: ev.value for ev in svc.events(s, rid)}
            extra.append(
                "Shu hafta · "
                + " ".join(
                    f"{item:%d} { {'done': '✓', 'skipped': '×'}.get(last.get(item.isoformat()), '·') }"
                    for i in range((today - begin).days + 1)
                    if (item := begin + timedelta(days=i)).isoweekday() in fields[0]
                )
            )
        if kind == "timer":
            seconds = (fields[1] or svc.epoch()) - fields[0]
            extra.append(
                f"{'Faol · ' if fields[1] is None else ''}{seconds // 3600} soat {(seconds // 60) % 60} daq."
            )
        if kind == "site" and r.extra.get("checked"):
            data = r.extra
            extra += [
                "🔴 Uzilish" if data.get("down") else "🟢 Uzilish qayd etilmagan",
                f"So‘nggi: {datetime.fromtimestamp(data['checked'], self.cfg.zone):%d.%m %H:%M}"
                f" · HTTP {data.get('status') or '—'} · {data['ms']} ms",
            ]
            extra.extend(
                f"{datetime.fromtimestamp(ev.stamp, self.cfg.zone):%d.%m %H:%M} · {'uzilish' if ev.value['down'] else 'tiklandi'}"
                for ev in [
                    e for e in svc.events(s, rid) if e.key.startswith("incident:")
                ][-6:]
            )
        if kind == "file":
            extra.append(f"{r.extra['size']:,} bayt")
        return r, extra

    async def detail(self, msg, kind, rid, edit=False):
        r, info = await self.db.run(self.info, kind, rid)
        body = [f"{MODULES[kind].title} · #{rid}", r.title]
        if r.status:
            body.append(f"Holat · {STATUS[r.status]}")
        for field, value in zip(MODULES[kind].fields, r.fields, strict=True):
            label, token, _ = rule(field)
            if value is not None:
                formatted = (
                    reports.money(value)
                    if (
                        kind
                        in {
                            "entry",
                            "debt",
                            "order",
                            "account",
                            "saving",
                            "budget",
                            "renew",
                        }
                        and token in {"money", "amount", "signed"}
                    )
                    else display(value, token, self.cfg.zone)
                )
                body.append(f"{label} · {formatted}")
        prefix = f"{kind} {rid} {r.rev}"
        rows = [[("✏ Tahrirlash", f"edit {prefix}"), ("🗑 O‘chirish", f"ask {prefix}")]]
        if r.status:
            statuses = [
                (STATUS[status], f"status {prefix} {status}")
                for status in MODULES[kind].statuses
                if status != r.status
            ]
            rows.extend(batched(statuses, 2))
        if kind in {"order", "debt"}:
            rows.append([("＋ To‘lov", f"pay {prefix}")])
        if kind == "habit":
            rows.extend(
                [
                    [
                        ("✓ Bajarildi", f"habit {prefix} done"),
                        ("O‘tkazildi", f"habit {prefix} skipped"),
                    ],
                    [("Belgilashni qaytarish", f"habit {prefix} undo")],
                ]
            )
        if kind == "reminder":
            rows.append([(f"+{m} daq.", f"snooze {prefix} {m}") for m in (10, 30, 60)])
        if kind == "idea":
            rows.append([("Loyihaga aylantirish", f"convert {prefix}")])
        if kind == "file":
            rows.append([("⬇ Yuklab olish", f"download {prefix}")])
        if kind == "note":
            rows.append([("⬇ Matn fayli", f"download {prefix}")])
        rows.append([("‹ Ro‘yxat", f"l {kind}"), *HOME])
        await self.render(msg, "\n".join(body + info), rows, edit=edit)

    async def form(self, msg, kind, rid=None, rev=None):
        r = await self.db.run(svc.record, rid, kind, rev) if rid else None
        fields = MODULES[kind].fields
        examples = [r.title if r else "Nom"]
        labels = ["1. Nom"]
        for i, field in enumerate(fields):
            label, typ, required = rule(field)
            labels.append(f"{i + 2}. {label}{' (majburiy)' if required else ''}")
            examples.append(
                display(r.fields[i], typ, self.cfg.zone)
                if r
                else (sample(typ) if required else "-")
            )
        self.begin("form", kind, rid, rev)
        await self.render(
            msg,
            "Har bir maydonni yangi qatorda yuboring. Ixtiyoriy joyga - qo‘ying. "
            "Bog‘lanish uchun tegishli yozuv raqamini kiriting. /cancel bekor qiladi.\n\n"
            + "\n".join(labels)
            + "\n\nNusxa uchun\n"
            + "\n".join(examples),
            [[("‹ Bekor qilish", f"v {kind} {rid}" if rid else f"l {kind}"), *HOME]],
            edit=True,
        )

    async def report_menu(self, msg, edit=True):
        await self.render(
            msg,
            "📊 Hisobotlar\nDavrni tanlang.",
            [
                [
                    ("Bugun", "report today"),
                    ("Hafta", "report week"),
                    ("Oy", "report month"),
                ],
                [("Sana oralig‘i", "report range")],
                HOME,
            ],
            edit=edit,
        )

    async def report(self, msg, start, end, fmt="text", edit=False):
        if start > end or (end - start).days > 365:
            raise Invalid("Sana oralig‘i 1–366 kun va o‘sish tartibida bo‘lishi kerak.")
        data = await self.db.run(
            reports.summary, start, end, svc.epoch(), self.cfg.zone
        )
        if fmt in {"csv", "png"}:
            await self.report_files(msg, data, start, end, fmt)
            return
        await self.render(
            msg,
            f"📊 {start:%d.%m.%Y} – {end:%d.%m.%Y}\n\n" + reports.report_text(data),
            [
                [
                    ("CSV", f"export {start} {end} csv"),
                    ("Grafik", f"export {start} {end} png"),
                ],
                [("‹ Hisobotlar", "reports"), *HOME],
            ],
            edit=edit,
        )

    async def settings(self, msg, edit=False):
        opt = await self.db.run(svc.setting, "options", DEFAULTS)
        heartbeat = await self.db.run(svc.setting, "heartbeat")
        latest = await asyncio.to_thread(storage.backups, self.cfg)
        names = [
            "Ertalab",
            "Kechqurun",
            "Dushanba",
            "Oyning birinchi kuni",
            "Backup",
            "Muddatlar",
            "Fayl kvotasi (MB)",
            "Monitoring tarixi (kun)",
        ]
        lines = [
            f"{label} · {opt[key]}" for label, key in zip(names, DEFAULTS, strict=True)
        ]
        last_tick = (
            datetime.fromtimestamp(heartbeat, self.cfg.zone).strftime("%d.%m %H:%M")
            if heartbeat
            else "Yo‘q"
        )
        body = [
            "⚙️ Sozlamalar · LIFE OS 1.0 RC",
            f"SQLite ochiq · Scheduler {last_tick}",
            f"Oxirgi backup · {latest[0].name if latest else 'Yo‘q'}",
            *lines,
        ]
        await self.render(
            msg,
            "\n".join(body),
            [
                [("✏ Jadval va limitlar", "options")],
                [("💾 Backup yaratish", "backup"), ("Backup ro‘yxati", "backups")],
                [("📐 Budjet", "l budget"), *HOME],
            ],
            edit=edit,
        )

    async def command(self, msg, mutation_key):
        content = msg.text or ""
        raw_command = (
            content.split(maxsplit=1)[0].split("@", 1)[0] if content.strip() else ""
        )
        if raw_command in {"/start", "/menu", "/cancel", "/help"}:
            self.draft = None
            if raw_command == "/help":
                await self.render(
                    msg,
                    "LIFE OS · Yordam\n/start va /menu bosh menyuni ochadi. "
                    "/cancel kiritilayotgan formani bekor qiladi.\n\n"
                    "Vazifa va loyihalarni muddat bilan kiriting. Moliyada avval Hisob oching. "
                    "Mijoz uchun Buyurtma yarating va uning To‘lov tugmasidan foydalaning. "
                    "Odatda 1–7 dushanbadan yakshanbagacha. Fayllar bo‘limida Yuklash orqali hujjat yoki rasm yuboring. "
                    "Vaqtni boshlab, qaytib kelganda to‘xtating. Monitoringga https://example.com/ kabi ochiq URL kiriting. "
                    "Sana namunasi 31.12.2026, vaqt 18:30, summa 150000. Bog‘lanish uchun ro‘yxatdagi # raqamni yozing.",
                    [HOME],
                )
            else:
                await self.home(msg)
            return
        if not self.draft:
            await self.render(msg, "Menyudan kerakli amalni tanlang.", [HOME])
            return
        draft = self.draft
        if svc.epoch() > draft.expires:
            self.draft = None
            await self.render(
                msg, "Kiritish muddati tugadi. Amalni qayta oching.", [HOME]
            )
            return
        try:
            await self.finish(msg, draft, content, mutation_key)
            self.draft = None
        except Invalid as exc:
            await msg.answer(str(exc))
        except (ValueError, OverflowError):
            await msg.answer(
                "Qiymat yoki sana formati noto‘g‘ri. Berilgan namunaga qarang."
            )

    async def finish(self, msg, draft, content, mutation_key):
        now = svc.epoch()
        lines = [line.strip() for line in content.splitlines()]
        action, args = draft.action, draft.args
        if action == "upload":
            await self.upload(msg, now, mutation_key)
        elif action == "form":
            kind, rid, rev = args
            title, fields = parse_form(kind, lines, self.cfg.zone)
            if kind == "file":
                title = storage.clean_name(title)
            r = await self.db.run(
                lambda s: svc.save(
                    s, kind, title, fields, now, rid=rid, rev=rev, key=mutation_key
                ),
                write=True,
            )
            if r:
                await self.detail(msg, kind, r.id)
        elif action == "search":
            self.queries[args[0]] = content[:120].strip()
            await self.listing(msg, args[0])
        elif action == "pay":
            if len(lines) != 3:
                raise Invalid("Summa, hisob ID va sanani 3 qatorda yuboring.")
            values = [
                parse_value(v, typ, self.cfg.zone)
                for v, typ in zip(lines, ("money", "@account", "date"), strict=True)
            ]
            kind, rid, rev = args
            await self.db.run(
                svc.make_payment, rid, rev, values, now, mutation_key, write=True
            )
            await self.detail(msg, kind, rid)
        elif action == "range":
            if len(lines) != 2:
                raise Invalid("Boshlanish va tugash sanasini 2 qatorda yuboring.")
            await self.report(
                msg,
                *(
                    date.fromisoformat(parse_value(v, "date", self.cfg.zone))
                    for v in lines
                ),
            )
        elif action == "options":
            if len(lines) != len(DEFAULTS):
                raise Invalid("Sozlamalarni 8 qatorda yuboring.")
            values = [
                parse_value(v, "time", self.cfg.zone) if v != "-" else v
                for v in lines[:6]
            ]
            quota, retention = map(int, lines[6:])
            if not 15 <= quota <= 1024 or not 1 <= retention <= 365:
                raise Invalid("Kvota 15–1024 MB, tarix 1–365 kun oralig‘ida bo‘lsin.")
            await self.db.run(
                svc.set_setting,
                "options",
                dict(zip(DEFAULTS, [*values, quota, retention], strict=True)),
                write=True,
            )
            await self.settings(msg)
        elif action == "timer":
            if len(lines) > 2:
                raise Invalid("Loyiha va vazifa ID sini ikki qatorda yuboring.")
            ids = [
                parse_value(v, "@task", self.cfg.zone) if v not in {"", "-"} else None
                for v in (lines + ["-", "-"])[:2]
            ]
            await self.db.run(
                svc.timer_action, True, now, mutation_key, *ids, write=True
            )
            await self.listing(msg, "timer")

    async def upload(self, msg, now, key):
        upload = msg.document or (msg.photo[-1] if msg.photo else None)
        if (
            upload is None
            or upload.file_size is None
            or not 0 < upload.file_size <= 15 * storage.MIB
        ):
            raise Invalid("Hujjat yoki rasm yuboring. Hajmi 15 MB gacha bo‘lsin.")
        title = storage.clean_name(
            msg.document.file_name if msg.document else f"rasm-{msg.message_id}.jpg"
        )
        async with self.lock:

            def capacity(s):
                quota = svc.setting(s, "options", DEFAULTS)["quota"] * storage.MIB
                if (
                    sum(r.extra["size"] for r in svc.all_of(s, "file"))
                    + upload.file_size
                    > quota
                ):
                    raise Invalid(
                        "Disk kvotasi to‘lgan. Faylni o‘chiring yoki kvotani oshiring."
                    )

            await self.db.run(capacity)
            stream = LimitedBuffer(15 * storage.MIB)
            await msg.bot.download(upload.file_id, destination=stream, timeout=50)
            data = stream.getvalue()
            if len(data) != upload.file_size:
                raise Invalid("Yuklangan fayl hajmi mos kelmadi.")
            blob_key, checksum = await asyncio.to_thread(
                storage.write_blob, self.cfg.files, data
            )
            try:
                metadata = {
                    "key": blob_key,
                    "sha256": checksum,
                    "size": len(data),
                    "file_id": upload.file_id,
                }
                r = await self.db.run(
                    lambda s: svc.save(
                        s, "file", title, [None, None], now, extra=metadata, key=key
                    ),
                    write=True,
                )
            except Exception:
                storage.blob(self.cfg.files, blob_key).unlink(missing_ok=True)
                raise
            if not r:
                storage.blob(self.cfg.files, blob_key).unlink(missing_ok=True)
        if r:
            await self.detail(msg, "file", r.id)

    async def callback(self, query, mutation_key):
        msg = query.message
        action = self.views.get(msg.message_id, {}).get(query.data)
        if action is None:
            await query.answer("Tugma eskirgan. /menu orqali qayta oching.")
            return
        await query.answer()
        self.draft = None
        try:
            await self.dispatch_callback(msg, action.split(), mutation_key)
        except Invalid as exc:
            await msg.answer(str(exc))
        except (ValueError, OSError) as exc:
            await msg.answer(
                str(exc)
                if isinstance(exc, ValueError)
                else "Disk yoki fayl amali bajarilmadi."
            )

    async def dispatch_callback(self, msg, parts, key):
        action, *args = parts
        now = svc.epoch()
        if action == "home":
            await self.home(msg, True)
        elif action == "g":
            title, kinds = GROUPS[args[0]]
            await self.render(
                msg,
                title,
                [*batched([(MODULES[k].title, f"l {k}") for k in kinds], 2), HOME],
                edit=True,
            )
        elif action == "l":
            await self.listing(msg, args[0], int(args[1]) if len(args) > 1 else 0, True)
        elif action == "v":
            await self.detail(msg, args[0], int(args[1]), True)
        elif action == "new":
            await self.form(msg, args[0])
        elif action == "edit":
            await self.form(msg, args[0], int(args[1]), int(args[2]))
        elif action in {"filters", "filter"}:
            kind = args[0]
            if action == "filters":
                states = [
                    *MODULES[kind].statuses,
                    *(("today", "tomorrow", "late") if kind == "task" else ()),
                ]
                await self.render(
                    msg,
                    "Filtrni tanlang.",
                    [
                        *batched(
                            [(STATUS[x], f"filter {kind} {x}") for x in states], 2
                        ),
                        [("Hammasi / tozalash", f"filter {kind} all")],
                        [("‹ Ro‘yxat", f"l {kind}"), *HOME],
                    ],
                    edit=True,
                )
            else:
                self.filters[kind] = None if args[1] == "all" else args[1]
                if args[1] == "all":
                    self.queries.pop(kind, None)
                await self.listing(msg, kind, edit=True)
        elif action == "search":
            self.begin("search", args[0])
            await self.render(
                msg,
                "Nom, izoh, teg yoki # raqam bo‘yicha qidiring. /cancel bekor qiladi.",
                [[("‹ Ro‘yxat", f"l {args[0]}"), *HOME]],
                edit=True,
            )
        elif action in {
            "ask",
            "delete",
            "status",
            "habit",
            "snooze",
            "convert",
            "pay",
            "download",
        }:
            kind, rid, rev = args[0], int(args[1]), int(args[2])
            if action == "ask":
                r = await self.db.run(svc.record, rid, kind, rev)
                await self.render(
                    msg,
                    f"#{rid} · {r.title}\nYozuvni o‘chirishni tasdiqlaysizmi?",
                    [
                        [
                            ("Ha, o‘chirish", f"delete {kind} {rid} {rev}"),
                            ("‹ Bekor", f"v {kind} {rid}"),
                        ],
                        HOME,
                    ],
                    edit=True,
                )
            elif action == "delete":
                async with self.lock:
                    r = await self.db.run(svc.erase, rid, rev, now, write=True)
                    if kind == "file":
                        storage.blob(self.cfg.files, r.extra["key"]).unlink(
                            missing_ok=True
                        )
                await self.listing(msg, kind, edit=True)
            elif action in {"status", "habit", "snooze"}:
                if action == "status":
                    await self.db.run(
                        svc.update_status, rid, rev, args[3], now, write=True
                    )
                elif action == "habit":
                    await self.db.run(
                        svc.checkin, rid, rev, self.today(), args[3], now, write=True
                    )
                else:
                    await self.db.run(
                        svc.snooze,
                        rid,
                        rev,
                        int(args[3]),
                        now,
                        self.cfg.zone,
                        write=True,
                    )
                await self.detail(msg, kind, rid, True)
            elif action == "convert":

                def convert(s):
                    src = svc.record(s, rid, "idea", rev)
                    return svc.save(
                        s,
                        "project",
                        src.title,
                        [src.fields[0], None, None, None, rid],
                        now,
                        key=key,
                    )

                project = await self.db.run(convert, write=True)
                if project:
                    await self.detail(msg, "project", project.id, True)
            elif action == "pay":
                await self.db.run(svc.record, rid, kind, rev)
                self.begin("pay", kind, rid, rev)
                await self.render(
                    msg,
                    "3 qator yuboring: summa, hisob ID, sana. /cancel bekor qiladi.\n\n"
                    f"150000\n1\n{self.today():%d.%m.%Y}",
                    [[("‹ Bekor", f"v {kind} {rid}"), *HOME]],
                    edit=True,
                )
            elif action == "download":
                async with self.lock:
                    r = await self.db.run(svc.record, rid, kind, rev)
                    if kind == "file":
                        path = storage.blob(self.cfg.files, r.extra["key"])
                        if (
                            not path.is_file()
                            or await asyncio.to_thread(storage.digest, path)
                            != r.extra["sha256"]
                        ):
                            raise Invalid("Lokal fayl topilmadi yoki o‘zgargan.")
                        doc = FSInputFile(path, filename=r.title)
                    else:
                        doc = BufferedInputFile(
                            f"{r.title}\n\n{r.fields[0] or ''}\n".encode(),
                            f"qayd-{rid}.txt",
                        )
                    await msg.answer_document(doc)
        elif action == "timer":
            if args[0] == "start":
                self.begin("timer")
                await self.render(
                    msg,
                    "Ixtiyoriy loyiha va vazifa ID sini ikki qatorda yuboring. "
                    "Bog‘lanishsiz boshlash uchun - yuboring.",
                    [[("‹ Bekor", "l timer"), *HOME]],
                    edit=True,
                )
            else:
                await self.db.run(svc.timer_action, False, now, key, write=True)
                await self.listing(msg, "timer", edit=True)
        elif action == "upload":
            self.begin("upload")
            await self.render(
                msg,
                "15 MB gacha rasm yoki hujjat yuboring. /cancel bekor qiladi.",
                [[("‹ Fayllar", "l file"), *HOME]],
                edit=True,
            )
        elif action == "reports":
            await self.report_menu(msg)
        elif action == "report":
            day = self.today()
            if args[0] == "range":
                self.begin("range")
                await self.render(
                    msg,
                    "Boshlanish va tugash sanasini alohida qatorda yuboring. "
                    f"\n\n{day.replace(day=1):%d.%m.%Y}\n{day:%d.%m.%Y}",
                    [[("‹ Hisobotlar", "reports"), *HOME]],
                    edit=True,
                )
            else:
                start = {
                    "today": day,
                    "week": day - timedelta(days=day.weekday()),
                    "month": day.replace(day=1),
                }[args[0]]
                await self.report(msg, start, day, edit=True)
        elif action == "export":
            await self.report(
                msg, date.fromisoformat(args[0]), date.fromisoformat(args[1]), args[2]
            )
        elif action == "settings":
            await self.settings(msg, True)
        elif action == "options":
            self.begin("options")
            current = await self.db.run(svc.setting, "options", DEFAULTS)
            await self.render(
                msg,
                "Sozlamalar ketma-ketligi: ertalab, kechqurun, dushanba, 1-kuni, "
                "backup, muddatlar, fayl kvotasi MB, monitoring tarixi kun. "
                "Vaqtni o‘chirish uchun - qo‘ying.\n\n"
                + "\n".join(str(current[k]) for k in DEFAULTS),
                [[("‹ Bekor", "settings"), *HOME]],
                edit=True,
            )
        elif action == "backup":
            async with self.lock:
                result = await asyncio.to_thread(storage.make_backup, self.cfg)
            await self.render(
                msg,
                f"Backup yaratildi · {result}",
                [[("‹ Sozlamalar", "settings"), *HOME]],
                edit=True,
            )
        elif action == "backups":
            names = await asyncio.to_thread(storage.backups, self.cfg)
            await self.render(
                msg,
                "Oxirgi backuplar\n"
                + ("\n".join(p.name for p in names[:12]) or "Hali yo‘q."),
                [[("‹ Sozlamalar", "settings"), *HOME]],
                edit=True,
            )


class LimitedBuffer(io.BytesIO):
    def __init__(self, limit):
        super().__init__()
        self.limit = limit

    def write(self, data):
        if self.tell() + len(data) > self.limit:
            raise Invalid("Fayl 15 MB dan katta.")
        return super().write(data)


def build(cfg, db, lock, session=None):
    bot = Bot(cfg.token, session=session)
    bot.session.middleware(OutboundGuard(cfg.admin))
    dispatcher = Dispatcher(disable_fsm=True)
    install_inbound(dispatcher, cfg.admin)
    ui = Interface(cfg, db, lock)
    router = Router()
    router.message.register(ui.command)
    router.callback_query.register(ui.callback)
    dispatcher.include_router(router)
    return bot, dispatcher
