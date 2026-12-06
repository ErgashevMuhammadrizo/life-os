from contextvars import ContextVar

from aiogram import BaseMiddleware
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.methods import (
    AnswerCallbackQuery,
    EditMessageText,
    GetFile,
    GetMe,
    GetUpdates,
    GetWebhookInfo,
    SendDocument,
    SendMessage,
)
from aiogram.types import Message

CALLBACK = ContextVar("authorized_callback", default=None)
OWNER_UPDATE = ContextVar("authorized_update", default=False)


def authorized(update, owner):
    payload = update.model_dump(exclude_none=True, exclude_unset=True)
    events = set(payload) - {"update_id"}
    if events == {"message"}:
        message = update.message
        sender = message.from_user
    elif events == {"callback_query"}:
        cb = update.callback_query
        message = cb.message
        sender = cb.from_user
        if (
            not isinstance(message, Message)
            or message.date.timestamp() <= 0
            or cb.inline_message_id is not None
        ):
            return False
    else:
        return False
    return bool(
        sender
        and sender.id == owner
        and not sender.is_bot
        and message.chat.type == "private"
        and message.chat.id == owner
        and message.sender_chat is None
        and not message.business_connection_id
    )


class OwnerOnly(BaseMiddleware):
    def __init__(self, owner):
        self.owner = owner

    async def __call__(self, handler, event, data):
        if not authorized(event, self.owner):
            return UNHANDLED
        callback = CALLBACK.set(
            event.callback_query.id if event.callback_query else None
        )
        incoming = OWNER_UPDATE.set(True)
        data["mutation_key"] = (
            f"callback:{event.callback_query.id}"
            if event.callback_query
            else f"message:{event.message.message_id}"
        )
        try:
            return await handler(event, data)
        finally:
            CALLBACK.reset(callback)
            OWNER_UPDATE.reset(incoming)


def install_inbound(dispatcher, owner):
    chain = dispatcher.update.outer_middleware
    original = list(chain)
    for middleware in original:
        chain.unregister(middleware)
    chain.register(OwnerOnly(owner))
    for middleware in original:
        chain.register(middleware)


class OutboundGuard:
    def __init__(self, owner):
        self.owner = owner

    async def __call__(self, make_request, bot, method):
        if isinstance(method, (GetMe, GetUpdates, GetWebhookInfo)):
            return await make_request(bot, method)
        if (
            isinstance(method, (SendMessage, SendDocument, EditMessageText))
            and method.chat_id == self.owner
            and not any(
                getattr(method, field, None) is not None
                for field in (
                    "business_connection_id",
                    "inline_message_id",
                    "message_thread_id",
                    "direct_messages_topic_id",
                )
            )
        ):
            return await make_request(bot, method)
        if (
            isinstance(method, AnswerCallbackQuery)
            and method.callback_query_id == CALLBACK.get()
        ):
            if not method.url:
                return await make_request(bot, method)
        if isinstance(method, GetFile) and OWNER_UPDATE.get():
            return await make_request(bot, method)
        raise PermissionError("Telegram amali bloklandi.")
