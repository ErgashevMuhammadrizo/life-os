"""Read configuration without including secrets in diagnostics."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    admin: int
    token: str = field(repr=False)
    database: Path = Path("data/lifeos.db")
    files: Path = Path("data/files")
    backups: Path = Path("data/backups")
    zone: ZoneInfo = ZoneInfo("Asia/Tashkent")
    log_level: str = "INFO"


def load(*, require_token=True, require_admin=True):
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "")
    admin = os.getenv("ADMIN_ID", "") if require_admin else "1"
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./data/lifeos.db")
    prefix = "sqlite+aiosqlite:///"
    if require_token and not re.fullmatch(
        r"[1-9][0-9]{4,15}:[A-Za-z0-9_-]{20,}", token
    ):
        raise ValueError("BOT_TOKEN ni .env faylida tekshiring.")
    if not re.fullmatch(r"[1-9][0-9]{0,15}", admin) or int(admin) >= 2**52:
        raise ValueError("ADMIN_ID musbat Telegram ID bo‘lishi kerak.")
    if (
        not url.startswith(prefix)
        or not url[len(prefix) :]
        or any(c in url for c in "?\x00")
    ):
        raise ValueError("DATABASE_URL lokal SQLite fayliga ishora qilishi kerak.")
    try:
        zone = ZoneInfo(os.getenv("TZ", "Asia/Tashkent"))
    except (ValueError, KeyError):
        raise ValueError("TZ noto‘g‘ri.") from None
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("LOG_LEVEL noto‘g‘ri.")
    paths = [
        Path(item).expanduser().resolve()
        for item in (
            url[len(prefix) :],
            os.getenv("FILE_DIR", "data/files"),
            os.getenv("BACKUP_DIR", "data/backups"),
        )
    ]
    db, files, backups = paths
    if any(
        parent == child or parent in child.parents
        for parent, child in (
            (files, db),
            (backups, db),
            (files, backups),
            (backups, files),
        )
    ):
        raise ValueError("DB, fayl va backup uchun alohida yo‘llar kiriting.")
    return Config(int(admin), token, db, files, backups, zone, level)
