"""Окно контекста: последние N сообщений и участники из него."""

from __future__ import annotations

from dataclasses import dataclass, replace

from gremlin.config import BehaviorConfig
from gremlin.models import Message, Participant
from gremlin.repositories import Store

# Грубая оценка: ~4 символа на токен + накладные расходы на роль.
CHARS_PER_TOKEN = 4
ROLE_OVERHEAD_TOKENS = 8
SYSTEM_OVERHEAD_TOKENS = 400
MIN_KEEP_MESSAGES = 10


@dataclass(slots=True)
class ContextWindow:
    messages: list[Message]
    participants: dict[int, Participant]
    dropped: int = 0


async def build_context(
    store: Store,
    chat_id: int,
    cfg: BehaviorConfig,
    after: str | None = None,
) -> ContextWindow:
    raw = await store.get_recent_messages(chat_id, cfg.context_messages, after)
    messages = [_truncate(message, cfg.context_message_chars) for message in raw]

    dropped = 0
    while (
        len(messages) > MIN_KEEP_MESSAGES and _estimate_tokens(messages) > cfg.history_token_budget
    ):
        messages.pop(0)
        dropped += 1

    user_ids = [m.user_id for m in messages if m.user_id and not m.is_bot]
    participants = await store.get_participants(chat_id, user_ids) if user_ids else {}
    return ContextWindow(messages=messages, participants=participants, dropped=dropped)


def _truncate(message: Message, limit: int) -> Message:
    if len(message.text) <= limit:
        return message
    return replace(message, text=message.text[: limit - 1].rstrip() + "…")


def _estimate_tokens(messages: list[Message]) -> int:
    chars = sum(len(m.text) for m in messages)
    return chars // CHARS_PER_TOKEN + len(messages) * ROLE_OVERHEAD_TOKENS + SYSTEM_OVERHEAD_TOKENS
