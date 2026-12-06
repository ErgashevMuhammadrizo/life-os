import fcntl
import os
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[1]
REVISION = "0001"


def secure_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)


@contextmanager
def instance_lock(path):
    secure_directory(path.parent)
    with path.with_suffix(path.suffix + ".lock").open("a") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Bu bazada boshqa LIFE OS jarayoni ishlayapti.") from None
        yield


def configure(connection, _):
    cursor = connection.cursor()
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def migrate(path, admin):
    secure_directory(path.parent)
    engine = create_engine(URL.create("sqlite+pysqlite", database=str(path)))
    event.listen(engine, "connect", configure)
    try:
        with engine.begin() as connection:
            connection.execute(text("BEGIN IMMEDIATE"))
            table = connection.execute(
                text(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'"
                )
            ).scalar()
            if table:
                owner = connection.execute(
                    text("SELECT value FROM settings WHERE key='owner'")
                ).scalar()
                if owner is None or str(owner) != str(admin):
                    raise ValueError(
                        "Bu bazaning Telegram egasi boshqa. ADMIN_ID ni tekshiring."
                    )
            cfg = AlembicConfig()
            cfg.set_main_option(
                "script_location", str(ROOT / "migrations").replace("%", "%%")
            )
            cfg.attributes["connection"] = connection
            command.upgrade(cfg, "head")
            if not table:
                connection.execute(
                    text("INSERT INTO settings(key,value) VALUES('owner', :owner)"),
                    {"owner": str(admin)},
                )
        os.chmod(path, 0o600)
    finally:
        engine.dispose()


class Database:
    def __init__(self, path):
        self.engine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=str(path))
        )
        event.listen(self.engine.sync_engine, "connect", configure)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def run(self, fn, *args, write=False):
        async with self.sessions.begin() as session:
            if write:
                await session.execute(text("BEGIN IMMEDIATE"))
            else:
                await session.execute(text("BEGIN"))
            return await session.run_sync(fn, *args)

    async def close(self):
        await self.engine.dispose()
