from datetime import date, datetime
from unittest.mock import AsyncMock

from aiogram.exceptions import TelegramRetryAfter
from aiogram.methods import SendMessage
from sqlalchemy import select

from app import services as svc
from app.jobs import DEFAULTS, Jobs, enqueue, schedule
from app.models import Notice


async def test_daily_weekly_monthly_and_renewal_slots(cfg, db):
    day = date(2026, 6, 1)  # Monday and first of month.
    now = int(datetime(2026, 6, 1, 9, 15, tzinfo=cfg.zone).timestamp())
    await db.run(
        lambda s: svc.save(
            s, "renew", "Domen", ["domain", "test", "2026-06-08", 50000], now
        ),
        write=True,
    )
    for _ in range(2):
        assert await db.run(schedule, now, cfg.zone, write=True)
    queued = await db.run(lambda s: s.scalars(select(Notice)).all())
    assert {n.key.split(":")[1] for n in queued if n.key.startswith("report:")} == {
        "morning",
        "weekly",
        "monthly",
    }
    assert sum(n.key.startswith("alert:") for n in queued) == 1
    assert await db.run(svc.setting, "heartbeat") == now
    await db.run(svc.set_setting, "options", {**DEFAULTS, "backup": "-"}, write=True)
    assert not await db.run(schedule, now, cfg.zone, write=True)
    assert day.isoformat() in queued[0].key


async def test_jobs_catch_rate_limit_and_retry(cfg, db, monkeypatch):
    import asyncio

    from app import jobs as module

    now = 1796542500
    monkeypatch.setattr(module, "epoch", lambda: now)
    await db.run(svc.set_setting, "options", {**DEFAULTS, "backup": "-"}, write=True)
    await db.run(enqueue, "test", "Eslatma", now, write=True)
    bot = AsyncMock()
    bot.send_message.side_effect = TelegramRetryAfter(
        SendMessage(chat_id=cfg.admin, text="Eslatma"), "retry", 40
    )
    work = Jobs(cfg, db, bot, asyncio.Lock())
    await work.tick()
    queued = await db.run(lambda s: s.get(Notice, "test"))
    assert queued.state == "pending" and queued.due == now + 40
    now += 41
    bot.send_message.side_effect = None
    await work.tick()
    queued = await db.run(lambda s: s.get(Notice, "test"))
    assert queued.state == "sent"
    assert bot.send_message.call_args_list[0].args == (cfg.admin, "Eslatma")
