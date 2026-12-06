"""Managed file blobs and verified offline backups."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from app.db import REVISION, secure_directory
from app.schema import Invalid

KEY = re.compile(r"[0-9a-f]{32}")
MAX_BACKUP = 3 * 1024**3
MIB = 1024**2


def clean_name(name):
    name = str(name or "fayl").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c.isprintable()).strip(" .")
    return name[:120] or "fayl"


def blob(root, key):
    if not KEY.fullmatch(key):
        raise Invalid("Fayl identifikatori noto‘g‘ri.")
    path = root / key
    if root.is_symlink() or path.is_symlink():
        raise Invalid("Fayl yo‘li xavfsiz emas.")
    return path


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_blob(root, data):
    secure_directory(root)
    path = blob(root, uuid4().hex)
    fd, pending = tempfile.mkstemp(dir=root, prefix=".upload-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)
        return path.name, hashlib.sha256(data).hexdigest()
    finally:
        Path(pending).unlink(missing_ok=True)


def sqlite_open(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)


def verify_db(path, owner):
    with closing(sqlite_open(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise Invalid("SQLite snapshot shikastlangan.")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise Invalid("SQLite bog‘lanishlari shikastlangan.")
        if db.execute("SELECT version_num FROM alembic_version").fetchone() != (
            REVISION,
        ):
            raise Invalid("Backup sxemasi mos kelmadi.")
        bound = db.execute("SELECT value FROM settings WHERE key='owner'").fetchone()
        if not bound or str(bound[0]) != str(owner):
            raise Invalid("Backup egasi mos kelmadi.")
        files = {}
        for (extra,) in db.execute("SELECT extra FROM records WHERE kind='file'"):
            meta = json.loads(extra)
            key = meta["key"]
            if not KEY.fullmatch(key) or key in files:
                raise Invalid("Backupda fayl ma’lumoti noto‘g‘ri.")
            files[key] = meta["sha256"]
        return files


def sqlite_snapshot(source, target):
    with closing(sqlite_open(source)) as db, closing(sqlite3.connect(target)) as copy:
        db.backup(copy)
        copy.execute("PRAGMA journal_mode=DELETE")


def make_backup(cfg):
    secure_directory(cfg.backups)
    name = (
        datetime.now(cfg.zone).strftime("%Y%m%d-%H%M%S")
        + "-"
        + uuid4().hex[:8]
        + ".zip"
    )
    with tempfile.TemporaryDirectory(dir=cfg.backups) as tmp:
        db = Path(tmp) / "db.sqlite"
        sqlite_snapshot(cfg.database, db)
        file_hashes = verify_db(db, cfg.admin)
        files = {
            "db.sqlite": db,
            **{f"files/{key}": blob(cfg.files, key) for key in file_hashes},
        }
        hashes = {key: digest(path) for key, path in files.items()}
        if any(
            hashes[f"files/{key}"] != checksum for key, checksum in file_hashes.items()
        ):
            raise Invalid("Fayl nazorat summasi mos kelmadi.")
        if sum(path.stat().st_size for path in files.values()) > MAX_BACKUP:
            raise Invalid("Backup hajmi cheklovdan katta.")
        archive = Path(tmp) / "archive.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as zf:
            for filename, path in files.items():
                zf.write(path, filename)
            zf.writestr("manifest.json", json.dumps({"format": 1, "sha256": hashes}))
        os.chmod(archive, 0o600)
        os.replace(archive, cfg.backups / name)
    return name


def backups(cfg):
    return sorted(
        (
            p
            for p in cfg.backups.glob("*.zip")
            if re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{8}\.zip", p.name)
            and not p.is_symlink()
        ),
        reverse=True,
    )


def prune(cfg):
    days, weeks = set(), set()
    for path in backups(cfg):
        day = datetime.strptime(path.name[:8], "%Y%m%d").date()
        year, week, _ = day.isocalendar()
        if day not in days and len(days) < 7:
            days.add(day)
            continue
        if day not in days and (year, week) not in weeks and len(weeks) < 4:
            weeks.add((year, week))
            continue
        path.unlink()


def unpack(path, tmp, owner):
    with ZipFile(path) as archive:
        items = archive.infolist()
        names = {item.filename for item in items}
        if (
            len(items) != len(names)
            or len(items) > 20002
            or sum(i.file_size for i in items) > MAX_BACKUP + MIB
        ):
            raise Invalid("Backup hajmi yoki fayl soni noto‘g‘ri.")
        for item in items:
            if stat.S_ISLNK(item.external_attr >> 16) or not (
                item.filename in {"manifest.json", "db.sqlite"}
                or re.fullmatch(r"files/[0-9a-f]{32}", item.filename)
            ):
                raise Invalid("Backupdagi yo‘l xavfsiz emas.")
        if (
            not {"manifest.json", "db.sqlite"} <= names
            or archive.getinfo("manifest.json").file_size > MIB
        ):
            raise Invalid("Manifest yoki baza topilmadi.")
        manifest = json.loads(archive.read("manifest.json"))
        hashes = manifest.get("sha256")
        if (
            manifest.get("format") != 1
            or not isinstance(hashes, dict)
            or set(hashes) != names - {"manifest.json"}
        ):
            raise Invalid("Backup manifesti noto‘g‘ri.")
        directory = tmp / "files"
        secure_directory(directory)
        for name, checksum in hashes.items():
            file = tmp / name
            with archive.open(name) as source, file.open("xb") as dest:
                shutil.copyfileobj(source, dest, 128 * 1024)
            if digest(file) != checksum:
                raise Invalid("Backup nazorat summasi mos kelmadi.")
    db = tmp / "db.sqlite"
    if {f"files/{k}": v for k, v in verify_db(db, owner).items()} != {
        k: v for k, v in hashes.items() if k != "db.sqlite"
    }:
        raise Invalid("Backup fayl bog‘lanishlari mos kelmadi.")
    return db, directory


def recover(cfg, path, *, replace=False):
    secure_directory(cfg.database.parent)
    with tempfile.TemporaryDirectory(dir=cfg.database.parent) as name:
        db, files = unpack(path, Path(name), cfg.admin)
        if not replace:
            return
        if cfg.database.exists():
            verify_db(cfg.database, cfg.admin)
            make_backup(cfg)
        secure_directory(cfg.files)
        # Add the restored blobs before swapping the DB. The old DB stays usable
        # with its existing blob keys until the single atomic DB replacement.
        for src in files.iterdir():
            target = blob(cfg.files, src.name)
            if target.exists():
                if digest(target) != digest(src):
                    raise Invalid("Mavjud fayl bilan tiklanayotgan fayl mos kelmadi.")
                continue
            with tempfile.NamedTemporaryFile(dir=cfg.files, delete=False) as pending:
                temp = Path(pending.name)
                try:
                    with src.open("rb") as stream:
                        shutil.copyfileobj(stream, pending)
                    pending.flush()
                    os.fsync(pending.fileno())
                    os.replace(temp, target)
                finally:
                    temp.unlink(missing_ok=True)
        if cfg.database.exists():
            with closing(sqlite3.connect(cfg.database)) as current:
                if (
                    current.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
                    != 0
                ):
                    raise Invalid("Bazani boshqa jarayon ishlatyapti.")
                if (
                    current.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
                    != "delete"
                ):
                    raise Invalid("Ulanishlar ochiq. Botni to‘xtating.")
        os.chmod(db, 0o600)
        os.replace(db, cfg.database)
        for path in cfg.files.iterdir():
            if (
                KEY.fullmatch(path.name)
                and not (files / path.name).exists()
                and not path.is_symlink()
            ):
                path.unlink(missing_ok=True)
