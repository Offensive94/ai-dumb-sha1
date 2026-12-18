"""Обработка обычных сообщений чата."""

from __future__ import annotations

import logging
import time
from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message
from aiogram.utils.chat_action import ChatActionSender

from gremlin.actions import TOOL_DEFINITIONS, make_tool_executor
from gremlin.app import AppContext
from gremlin.context import build_context
from gremlin.llm import LLMError
from gremlin.models import Message as StoredMessage
from gremlin.moderation import clean_reply, pick_fallback
from gremlin.prompts import build_chat_messages
from gremlin.triggers import is_addressed, is_mentioned

logger = logging.getLogger(__name__)
router = Router(name="chat")


@router.message(F.text)
async def handle_text(message: Message, app: AppContext, bot: Bot) -> None:
    if message.chat.type not in {"group", "supergroup"}:
        return

    user = message.from_user
    if user is None or user.is_bot:
        return

    text = message.text or ""
    if text.startswith("/"):
        return

    allowed = await app.ensure_allowed_chat()
    if allowed == 0:
        if user.id not in app.config.admins.owner_ids:
            return
    elif message.chat.id != allowed:
        return

    display_name = user.full_name or user.username or f"id{user.id}"
    await app.store.add_message(
        chat_id=message.chat.id,
        message_id=message.message_id,
        user_id=user.id,
        username=user.username,
        display_name=display_name,
        text=text,
        is_bot=False,
        keep=app.config.behavior.stored_messages,
    )
    await app.store.touch_participant(message.chat.id, user.id, user.username, display_name)

    replied_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.id == app.bot_id
    )
    decision = app.triggers.decide(
        chat_id=message.chat.id,
        text=text,
        mentioned=is_mentioned(text, app.bot_username),
        addressed=is_addressed(text, app.config.behavior.address_triggers),
        reply_to_bot=replied_to_bot,
        is_command=False,
        now=time.monotonic(),
    )
    if not decision.reply:
        logger.debug("skip chat_id=%s reason=%s", message.chat.id, decision.reason)
        return

    logger.info("reply triggered chat_id=%s reason=%s", message.chat.id, decision.reason)
    await respond(message, app, bot)


async def respond(message: Message, app: AppContext, bot: Bot) -> None:
    chat_id = message.chat.id
    reset_at = await app.store.get_setting(chat_id, "reset_at")
    window = await build_context(app.store, chat_id, app.config.behavior, after=reset_at)
    trigger = _stored_from_telegram(message, app)
    prompt = build_chat_messages(
        app.config,
        message.chat.title or "чат",
        window,
        trigger,
        chat_notes=await app.chat_notes(chat_id),
        chat_participants=await app.store.list_participants(chat_id),
    )
    sender = message.from_user

    result = None
    reply_text: str | None = None
    try:
        async with ChatActionSender.typing(bot=bot, chat_id=chat_id):
            result = await app.llm.generate(
                prompt,
                tools=TOOL_DEFINITIONS,
                tool_executor=make_tool_executor(
                    app, chat_id, sender.id if sender is not None else 0
                ),
            )
        reply_text = clean_reply(
            result.text,
            bot_name=app.config.bot.name,
            max_chars=app.config.behavior.max_reply_chars,
        )
    except LLMError as exc:
        logger.warning("llm failed chat_id=%s: %s", chat_id, exc)
    except TelegramBadRequest as exc:
        logger.warning("typing action failed chat_id=%s: %s", chat_id, exc)

    if not reply_text:
        reply_text = pick_fallback(app.config.fallbacks)

    try:
        sent = await message.reply(reply_text, parse_mode=None, disable_web_page_preview=True)
    except TelegramBadRequest as exc:
        logger.warning("reply failed chat_id=%s: %s", chat_id, exc)
        return

    app.triggers.register_reply(chat_id, time.monotonic())

    if sent.text:
        await app.store.add_message(
            chat_id=chat_id,
            message_id=sent.message_id,
            user_id=app.bot_id,
            username=app.bot_username,
            display_name=app.config.bot.name,
            text=sent.text,
            is_bot=True,
            keep=app.config.behavior.stored_messages,
        )

    if result is not None:
        await app.store.log_usage(
            chat_id=chat_id,
            model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms,
        )


def _stored_from_telegram(message: Message, app: AppContext) -> StoredMessage:
    user = message.from_user
    return StoredMessage(
        id=0,
        chat_id=message.chat.id,
        message_id=message.message_id,
        user_id=user.id if user else None,
        username=user.username if user else None,
        display_name=user.full_name if user else "кто-то",
        text=message.text or "",
        is_bot=bool(user and user.id == app.bot_id),
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )
