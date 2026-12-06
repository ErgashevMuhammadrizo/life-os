import asyncio
from datetime import datetime, timezone

import pytest
from aiogram.client.session.base import BaseSession
from aiogram.methods import AnswerCallbackQuery, GetUpdates, GetWebhookInfo, SendMessage
from aiogram.types import Message, Update, User, WebhookInfo

from app.bot import MENU, build
from app.config import load
from app.main import Redactor
from app.models import Processed, Record


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.counter = 900
        self.closed = False

    async def close(self):
        self.closed = True

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        name = method.__api_method__
        if name in {"sendMessage", "editMessageText", "sendDocument"}:
            self.counter += 1
            return Message(
                message_id=self.counter
                if name != "editMessageText"
                else method.message_id,
                date=datetime.now(timezone.utc),
                chat={"id": method.chat_id, "type": "private"},
                text=getattr(method, "text", None),
            )
        if name == "getMe":
            return User(
                id=1111111, is_bot=True, first_name="Test", username="local_test_bot"
            )
        if name == "getWebhookInfo":
            return WebhookInfo(
                url="", has_custom_certificate=False, pending_update_count=0
            )
        if name == "getUpdates":
            await asyncio.sleep(0.001)
            return []
        return True


def message(
    owner, *, chat=None, typ="private", sender=True, text="/start", mid=100, **other
):
    msg = dict(
        message_id=mid,
        date=1,
        chat={"id": owner if chat is None else chat, "type": typ},
        **other,
    )
    if text is not None:
        msg["text"] = text
    if sender:
        msg["from"] = {"id": owner, "is_bot": False, "first_name": "User"}
    return msg


def callback(owner, **other):
    return {
        "id": "callback",
        "from": {"id": owner, "is_bot": False, "first_name": "User"},
        "chat_instance": "private",
        "data": "forged",
        **other,
    }


@pytest.mark.parametrize(
    "case",
    [
        "stranger",
        "stranger_text",
        "photo",
        "document",
        "group",
        "channel",
        "no_sender",
        "inline",
        "stranger_callback",
        "wrong_private",
        "edited",
        "business",
        "inline_query",
        "bot_sender",
        "unknown",
        "multiple",
        "inaccessible",
    ],
)
async def test_silent_rejections(cfg, db, case):
    owner = cfg.admin
    other = owner + 1
    media = {"file_id": "file", "file_unique_id": "unique"}
    bot_msg = message(owner, mid=900)
    updates = {
        "stranger": {"message": message(other)},
        "stranger_text": {"message": message(other, text="secret")},
        "photo": {
            "message": message(
                other, text=None, photo=[{**media, "width": 5, "height": 5}]
            )
        },
        "document": {"message": message(other, text=None, document=media)},
        "group": {"message": message(owner, chat=-12, typ="group")},
        "channel": {
            "channel_post": message(owner, chat=-99, typ="channel", sender=False)
        },
        "no_sender": {"message": message(owner, sender=False)},
        "inline": {"callback_query": callback(owner, inline_message_id="inline")},
        "stranger_callback": {"callback_query": callback(other, message=bot_msg)},
        "wrong_private": {"message": message(owner, chat=other)},
        "edited": {"edited_message": message(owner)},
        "business": {"message": message(owner, business_connection_id="business")},
        "inline_query": {
            "inline_query": {
                "id": "1",
                "from": bot_msg["from"],
                "query": "",
                "offset": "",
            }
        },
        "bot_sender": {
            "message": {**bot_msg, "from": {**bot_msg["from"], "is_bot": True}}
        },
        "unknown": {"unknown_payload": {"owner": owner}},
        "multiple": {"message": bot_msg, "edited_message": bot_msg},
        "inaccessible": {
            "callback_query": callback(owner, message={**bot_msg, "date": 0})
        },
    }
    session = FakeSession()
    bot, dp = build(cfg, db, asyncio.Lock(), session)
    hits = []

    async def spy(handler, event, data):
        hits.append(1)
        return await handler(event, data)

    dp.update.outer_middleware(spy)
    await dp.feed_update(bot, Update.model_validate({"update_id": 1, **updates[case]}))
    assert not session.calls
    assert not hits
    assert await db.run(
        lambda s: not s.query(Record).count() and not s.query(Processed).count()
    )


async def test_private_start_all_home_buttons_and_forgery(cfg, db):
    session = FakeSession()
    bot, dp = build(cfg, db, asyncio.Lock(), session)
    counter = 0

    async def feed(**payload):
        nonlocal counter
        counter += 1
        await dp.feed_update(
            bot, Update.model_validate({"update_id": counter, **payload})
        )
        return session.calls[-1]

    for index in range(len(MENU)):
        home = await feed(message=message(cfg.admin, mid=100 + index))
        assert home.__api_method__ == "sendMessage" and "Salom" in home.text
        buttons = [b for row in home.reply_markup.inline_keyboard for b in row]
        assert len(buttons) == 14
        cb_data = buttons[index].callback_data
        page = await feed(
            callback_query={
                **callback(cfg.admin, message=message(cfg.admin, mid=session.counter)),
                "id": f"c{index}",
                "data": cb_data,
            }
        )
        assert page.__api_method__ == "editMessageText"
        assert len(cb_data.encode()) <= 64
    forged = await feed(
        callback_query=callback(cfg.admin, message=message(cfg.admin, mid=1))
    )
    assert isinstance(forged, AnswerCallbackQuery)
    assert "eskirgan" in forged.text
    assert await db.run(lambda s: s.query(Record).count()) == 0


async def test_guard_blocks_other_destinations(cfg, db):
    session = FakeSession()
    bot, _ = build(cfg, db, asyncio.Lock(), session)
    for method in (
        SendMessage(chat_id=cfg.admin + 1, text="x"),
        SendMessage(chat_id=cfg.admin, text="x", business_connection_id="a"),
        AnswerCallbackQuery(callback_query_id="forged"),
    ):
        with pytest.raises(PermissionError):
            await bot(method)
    assert not session.calls
    await bot.send_message(cfg.admin, "ok")
    assert len(session.calls) == 1


def test_bad_config(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "invalid-token")
    monkeypatch.setenv("ADMIN_ID", "0")
    with pytest.raises(ValueError, match="BOT_TOKEN") as err:
        load()
    assert "invalid-token" not in str(err.value)
    with pytest.raises(ValueError, match="ADMIN_ID"):
        load(require_token=False)


def test_redaction(cfg):
    import logging

    entry = logging.LogRecord("test", 40, "", 0, "%s test", (cfg.token,), None)
    assert Redactor(cfg.token).filter(entry)
    assert cfg.token not in entry.getMessage()


async def test_startup_with_fake_polling(cfg, db):
    from app.main import polling

    class StopSession(FakeSession):
        async def make_request(self, bot, method, timeout=None):
            if isinstance(method, GetUpdates) and method.timeout:
                self.calls.append(method)
                raise RuntimeError("fake shutdown")
            return await super().make_request(bot, method, timeout)

    # Use the dispatcher's signal-free stop hook so polling exits normally.
    from unittest.mock import patch
    from aiogram import Dispatcher

    async def start(dispatcher, bot, **kwargs):
        assert kwargs["allowed_updates"] == ["message", "callback_query"]
        assert kwargs["handle_as_tasks"] is False
        assert (await bot.me()).is_bot

    session = StopSession()
    with patch.object(Dispatcher, "start_polling", start):
        await polling(cfg, session)
    assert session.closed and isinstance(session.calls[0], GetWebhookInfo)


async def test_bot_task_create_cancel_status_and_delete(cfg, db):
    from app.services import all_of

    session = FakeSession()
    bot, dp = build(cfg, db, asyncio.Lock(), session)
    serial = 10

    async def feed(**payload):
        nonlocal serial
        serial += 1
        await dp.feed_update(
            bot, Update.model_validate({"update_id": serial, **payload})
        )
        return session.calls[-1]

    async def say(value, mid=None):
        return await feed(
            message=message(cfg.admin, mid=mid or (100 + serial), text=value)
        )

    async def click(button):
        reply = session.calls[-1]
        mid = (
            reply.message_id
            if reply.__api_method__ == "editMessageText"
            else session.counter
        )
        data = next(
            b.callback_data
            for row in reply.reply_markup.inline_keyboard
            for b in row
            if button in b.text
        )
        return await feed(
            callback_query={
                **callback(cfg.admin, message=message(cfg.admin, mid=mid)),
                "id": f"c{serial}",
                "data": data,
            }
        )

    await say("/start")
    await click("Vazifalar")
    await click("Qo‘shish")
    await say("/cancel")
    assert await db.run(all_of, "task") == []
    await click("Vazifalar")
    await click("Qo‘shish")
    task = "Yakunlash <x>\nIzoh & test\n31.12.2026\n2\n-\nTelegram\n-"
    mid = 144
    result = await say(task, mid)
    assert "&lt;x&gt;" in result.text and "&amp;" in result.text
    await click("Bajarildi")
    (one,) = await db.run(all_of, "task")
    assert one.status == "done"
    await click("O‘chirish")
    await click("Ha, o‘chirish")
    assert await db.run(all_of, "task") == []
    await click("Qo‘shish")
    await say(task, mid)
    assert await db.run(all_of, "task") == []


async def test_file_upload_disk_and_quota(cfg, db, monkeypatch):
    from aiogram import Bot
    from app.bot import Interface
    from app.services import all_of, set_setting
    from app.jobs import DEFAULTS
    from app.storage import blob

    session = FakeSession()
    bot, _ = build(cfg, db, asyncio.Lock(), session)
    ui = Interface(cfg, db, asyncio.Lock())
    item = {
        "file_id": "abc",
        "file_unique_id": "unique",
        "file_name": "../../qayd.txt",
        "file_size": 3,
    }
    payload = Message.model_validate(
        message(cfg.admin, text=None, document=item), context={"bot": bot}
    )

    async def download(self, file, destination, timeout):
        assert file == "abc"
        destination.write(b"abc")

    monkeypatch.setattr(Bot, "download", download)
    await ui.upload(payload, 3, "key")
    (stored,) = await db.run(all_of, "file")
    assert stored.title == "qayd.txt"
    assert blob(cfg.files, stored.extra["key"]).read_bytes() == b"abc"

    await db.run(set_setting, "options", {**DEFAULTS, "quota": 0}, write=True)
    from app.schema import Invalid

    with pytest.raises(Invalid, match="kvotasi"):
        await ui.upload(payload, 4, "second")
    assert len(list(cfg.files.iterdir())) == 1
