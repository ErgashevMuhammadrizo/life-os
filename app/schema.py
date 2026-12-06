"""Module fields and shared validation used by Telegram and services."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


class Invalid(ValueError):
    pass


@dataclass(frozen=True)
class Module:
    title: str
    fields: tuple[str, ...]
    statuses: tuple[str, ...] = ()


M = Module
MODULES = {
    "task": M(
        "📋 Vazifalar",
        (
            "Izoh|text",
            "Muddat|date",
            "Ustuvorlik|1/2/3",
            "Loyiha|@project",
            "Teglar|text",
            "Takror|daily/weekly/monthly",
        ),
        ("todo", "in_progress", "done", "canceled"),
    ),
    "project": M(
        "🚀 Loyihalar",
        (
            "Tavsif|text",
            "Boshlanish|date",
            "Muddat|date",
            "Mijoz|@client",
            "G‘oya|@idea",
        ),
        ("active", "paused", "done", "archived"),
    ),
    "bug": M(
        "🐞 Xatolar",
        ("Loyiha|@!project", "Daraja|low/medium/high/critical", "Izoh|text"),
        ("open", "fixed", "closed"),
    ),
    "mile": M(
        "🏁 Bosqichlar",
        ("Loyiha|@!project", "Muddat|date", "Izoh|text"),
        ("todo", "done"),
    ),
    "account": M(
        "🏦 Hisoblar", ("Turi|!cash/card/other", "Boshlang‘ich balans|!signed")
    ),
    "entry": M(
        "💵 Pul harakati",
        (
            "Turi|!income/expense/transfer",
            "Summa|!money",
            "Hisob|@!account",
            "Qabul qiluvchi hisob|@account",
            "Sana|!date",
            "Kategoriya|text",
            "Loyiha|@project",
            "Mijoz|@client",
            "Izoh|text",
        ),
    ),
    "debt": M(
        "🤝 Qarzlar",
        ("Turi|!payable/receivable", "Summa|!money", "Muddat|date", "Izoh|text"),
    ),
    "budget": M("📐 Oylik budjet", ("Limit|!money",)),
    "saving": M("💰 Jamg‘arma", ("Maqsad|!money", "Yig‘ilgan|amount", "Muddat|date")),
    "client": M(
        "👥 Mijozlar",
        ("Telefon|text", "Telegram|text", "Izoh|text", "Aloqa sanasi|date"),
        ("lead", "contacted", "negotiation", "won", "lost"),
    ),
    "order": M(
        "📦 Buyurtmalar",
        ("Mijoz|@!client", "Summa|!money", "Muddat|date", "Izoh|text"),
        ("new", "active", "done", "canceled"),
    ),
    "goal": M(
        "🎯 Maqsadlar",
        (
            "Maqsad qiymati|!money",
            "Birlik|!text",
            "Joriy qiymat|amount",
            "Muddat|date",
            "Davr|daily/weekly/monthly/yearly",
            "Nazorat nuqtasi|text",
        ),
    ),
    "habit": M(
        "🔥 Odatlar", ("Kunlar (1–7, vergul bilan)|!days", "Eslatma vaqti|time")
    ),
    "site": M(
        "🌐 HTTP monitoring",
        ("URL|!url", "Interval (daq.)|interval", "Ketma-ket xatolar soni|threshold"),
    ),
    "renew": M(
        "🗓 Yangilanishlar",
        (
            "Turi|!domain/hosting/subscription",
            "Provayder|text",
            "Tugash sanasi|!date",
            "Narx|amount",
        ),
    ),
    "reminder": M(
        "⏰ Eslatmalar",
        ("Sana va vaqt|!datetime", "Takror|daily/weekly/monthly"),
        ("active", "done", "canceled"),
    ),
    "idea": M(
        "💡 G‘oyalar",
        ("Matn|text", "Teglar|text", "Qadalgan|yes/no"),
        ("idea", "planned", "archived"),
    ),
    "note": M("📝 Qaydlar", ("Matn|text", "Teglar|text", "Qadalgan|yes/no")),
    "file": M("📁 Fayllar", ("Kategoriya|text", "Teglar|text")),
    "timer": M(
        "⏱ Vaqt",
        ("Boshlanish|!datetime", "Tugash|datetime", "Loyiha|@project", "Vazifa|@task"),
    ),
}
EXAMPLES = {
    "date": "31.12.2026",
    "datetime": "31.12.2026 18:30",
    "time": "08:30",
    "text": "Matn",
    "days": "1,3,5",
    "money": "150000",
    "signed": "0",
    "amount": "0",
    "interval": "5",
    "threshold": "2",
    "url": "https://example.com/",
}


def rule(field):
    label, raw = field.split("|")
    return label, raw.replace("!", ""), "!" in raw


def sample(kind):
    if kind.startswith("@"):
        return "1"
    return EXAMPLES.get(kind, kind.split("/")[0])


def parse_value(value, kind, zone):
    if kind in {"date", "datetime", "time"}:
        fmt = {"date": "%d.%m.%Y", "datetime": "%d.%m.%Y %H:%M", "time": "%H:%M"}[kind]
        parsed = datetime.strptime(value, fmt)
        if kind == "date":
            return parsed.date().isoformat()
        if kind == "time":
            return parsed.strftime("%H:%M")
        local = parsed.replace(tzinfo=zone)
        timestamp = int(local.timestamp())
        if datetime.fromtimestamp(timestamp, zone).replace(tzinfo=None) != parsed:
            raise ValueError
        return timestamp
    if kind.startswith("@") or kind in {
        "money",
        "amount",
        "signed",
        "interval",
        "threshold",
    }:
        n = int(value.replace(" ", ""))
        lo, hi = {
            "signed": (-(10**12), 10**12),
            "amount": (0, 10**12),
            "interval": (1, 1440),
            "threshold": (1, 10),
        }.get(kind, (1, 10**12))
        if lo <= n <= hi:
            return n
        raise ValueError
    if kind == "days":
        days = sorted({int(part.strip()) for part in value.split(",")})
        if days and 1 <= days[0] <= days[-1] <= 7:
            return days
        raise ValueError
    if kind == "url":
        from app.monitor import validate_url

        return validate_url(value)
    if kind == "text" or value in kind.split("/"):
        return value
    raise ValueError


def parse_form(kind, lines, zone):
    module = MODULES[kind]
    if not lines or not 1 <= len(lines[0]) <= 100:
        raise Invalid("Nom 1–100 belgidan iborat bo‘lsin.")
    if len(lines) > len(module.fields) + 1:
        raise Invalid("Qatorlar soni ko‘p. Har bir maydon uchun bitta qator yuboring.")
    values = []
    for index, field in enumerate(module.fields, 1):
        label, field_kind, required = rule(field)
        value = lines[index] if index < len(lines) else ""
        if value in {"", "-"} and not required:
            values.append(None)
            continue
        try:
            if value in {"", "-"} or len(value) > 2000:
                raise ValueError
            values.append(parse_value(value, field_kind, zone))
        except (ValueError, OverflowError):
            raise Invalid(
                f"{label} maydonini tekshiring. Namuna: {sample(field_kind)}"
            ) from None
    return lines[0], values


def display(value, kind, zone):
    if value is None:
        return "-"
    if kind == "date":
        return date.fromisoformat(value).strftime("%d.%m.%Y")
    if kind == "datetime":
        return datetime.fromtimestamp(value, zone).strftime("%d.%m.%Y %H:%M")
    if kind == "days":
        return ",".join(map(str, value))
    return str(value)


def next_day(day, repeat, anchor):
    from calendar import monthrange

    if repeat == "monthly":
        year, month = (
            (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
        )
        return date(year, month, min(anchor, monthrange(year, month)[1]))
    return day + timedelta(days=7 if repeat == "weekly" else 1)


def local_timestamp(day, clock, zone):
    return int(datetime.combine(day, time.fromisoformat(clock), zone).timestamp())
