import argparse
import asyncio
import logging
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import BadZipFile

from aiogram.exceptions import TelegramConflictError, TelegramUnauthorizedError
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app import storage
from app.bot import build
from app.config import load
from app.db import Database, instance_lock, migrate, secure_directory
from app.jobs import Jobs
from app.schema import Invalid
from app.services import all_of

LOG = logging.getLogger("lifeos")


class Redactor(logging.Filter):
    def __init__(self, token):
        self.token = token

    def filter(self, entry):
        if self.token:
            entry.msg = entry.getMessage().replace(self.token, "[yashirilgan]")
            entry.args = ()
        # Third-party tracebacks can include Telegram request URLs and parameters.
        entry.exc_info = entry.exc_text = entry.stack_info = None
        return True


def logs(cfg):
    handler = logging.StreamHandler()
    handler.addFilter(Redactor(cfg.token))
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logging.basicConfig(handlers=[handler], level=cfg.log_level, force=True)


async def cleanup_files(cfg, db):
    secure_directory(cfg.files)
    used = await db.run(lambda s: {r.extra["key"] for r in all_of(s, "file")})
    for path in cfg.files.iterdir():
        if (
            storage.KEY.fullmatch(path.name) and path.name not in used
        ) or path.name.startswith(".upload-"):
            if path.is_file() or path.is_symlink():
                path.unlink()


async def polling(cfg, session=None):
    db = Database(cfg.database)
    lock = asyncio.Lock()
    bot, dp = build(cfg, db, lock, session=session)
    jobs = Jobs(cfg, db, bot, lock)
    scheduler = AsyncIOScheduler(timezone=cfg.zone)
    stopping = False
    running = set()

    async def run_job(method):
        if stopping:
            return
        task = asyncio.current_task()
        running.add(task)
        try:
            await method()
        except Exception as exc:
            LOG.error("Scheduler %s xatosi (%s)", method.__name__, type(exc).__name__)
        finally:
            running.discard(task)

    async def tick():
        await run_job(jobs.tick)

    async def watch():
        await run_job(jobs.monitoring)

    try:
        webhook = await bot.get_webhook_info()
        if webhook.url:
            raise Invalid(
                "Webhook faol. Uni pending update’larni saqlagan holda o‘chiring."
            )
        # Fail fast if a polling consumer already owns this token.
        # Without an offset this request does not acknowledge pending updates.
        await bot.get_updates(
            timeout=0, limit=1, allowed_updates=["message", "callback_query"]
        )
        await cleanup_files(cfg, db)
        scheduler.add_job(tick, "interval", seconds=15, max_instances=1, coalesce=True)
        scheduler.add_job(watch, "interval", seconds=20, max_instances=1, coalesce=True)
        scheduler.start()
        await dp.start_polling(
            bot,
            allowed_updates=["message", "callback_query"],
            handle_as_tasks=False,
            close_bot_session=False,
        )
    finally:
        stopping = True
        if scheduler.running:
            scheduler.pause()
            if running:
                await asyncio.gather(*running, return_exceptions=True)
            scheduler.shutdown()
        await bot.session.close()
        await db.close()


async def telegram_admin(cfg, webhook=False):
    # These are explicit local operator tools. Polling uses a restricted session.
    from aiogram import Bot

    async with Bot(cfg.token) as bot:
        if webhook:
            await bot.delete_webhook(drop_pending_updates=False)
            print("Webhook o‘chirildi. Pending update’lar saqlandi.")
            return
        if (await bot.get_webhook_info()).url:
            raise Invalid("Webhook faol. Diagnostikadan oldin uni olib tashlang.")
        updates = await bot.get_updates(timeout=0, allowed_updates=["message"])
        ids = {
            u.message.from_user.id
            for u in updates
            if u.message
            and u.message.chat.type == "private"
            and u.message.from_user
            and not u.message.from_user.is_bot
        }
        print(
            "Private chat Telegram ID:",
            ", ".join(map(str, sorted(ids))) or "yo‘q. Botga /start yuboring.",
        )


def health(cfg):
    with closing(storage.sqlite_open(cfg.database)) as db:
        version = db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        owner = db.execute("SELECT value FROM settings WHERE key='owner'").fetchone()
        if version != storage.REVISION or (
            not owner or str(owner[0]) != str(cfg.admin)
        ):
            raise Invalid("Sxema yoki baza egasi mos emas.")
        pulse = db.execute(
            "SELECT value FROM settings WHERE key='heartbeat'"
        ).fetchone()
        free = shutil.disk_usage(cfg.database.parent).free // storage.MIB
        print(
            f"SQLite OK · sxema {version} · disk {free} MB · scheduler UTC epoch {pulse[0] if pulse else 'yo‘q'}"
        )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="LIFE OS")
    parser.add_argument(
        "action",
        choices=(
            "run",
            "migrate",
            "backup",
            "health",
            "verify",
            "restore",
            "admin-id",
            "clear-webhook",
        ),
    )
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    try:
        cfg = load(
            require_token=args.action in {"run", "admin-id", "clear-webhook"},
            require_admin=args.action != "admin-id",
        )
        logs(cfg)
        if args.action == "health":
            health(cfg)
            return
        if args.action in {"admin-id", "clear-webhook"}:
            with instance_lock(cfg.database):
                asyncio.run(telegram_admin(cfg, args.action == "clear-webhook"))
            return
        with instance_lock(cfg.database):
            if args.action in {"restore", "verify"}:
                if not args.archive or (args.action == "restore" and not args.confirm):
                    parser.error(
                        "ZIP yo‘lini ko‘rsating. Tiklash uchun --confirm qo‘shing."
                    )
                storage.recover(cfg, args.archive, replace=args.action == "restore")
                print(
                    "Tiklandi." if args.action == "restore" else "Backup tekshirildi."
                )
                return
            migrate(cfg.database, cfg.admin)
            if args.action == "backup":
                print(storage.make_backup(cfg))
            elif args.action == "run":
                asyncio.run(polling(cfg))
    except TelegramConflictError:
        parser.exit(
            2, "Telegram polling boshqa jarayonda ishlayapti. Uni to‘xtating.\n"
        )
    except TelegramUnauthorizedError:
        parser.exit(2, "Telegram tokenni qabul qilmadi. BOT_TOKEN ni tekshiring.\n")
    except (Invalid, ValueError) as exc:
        message = str(exc)
        if token := os.getenv("BOT_TOKEN"):
            message = message.replace(token, "[yashirilgan]")
        parser.exit(2, message + "\n")
    except (OSError, sqlite3.Error, BadZipFile) as exc:
        parser.exit(2, f"Disk yoki backup xatosi ({type(exc).__name__}).\n")
    except Exception as exc:
        parser.exit(2, f"LIFE OS xatosi ({type(exc).__name__}).\n")


if __name__ == "__main__":
    main()
