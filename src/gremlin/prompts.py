"""Сборка системного промпта и истории для LLM."""

from __future__ import annotations

from datetime import datetime, timezone

from gremlin.config import AppConfig
from gremlin.context import ContextWindow
from gremlin.models import Message, Participant

MAX_KNOWN_PARTICIPANTS = 50


def build_system_prompt(
    config: AppConfig,
    chat_title: str,
    participants: dict[int, Participant],
    now: datetime | None = None,
    chat_notes: str | None = None,
    chat_participants: list[Participant] | None = None,
) -> str:
    now = now or datetime.now(timezone.utc)
    bot = config.bot

    lines = [
        f"Ты — {bot.name}, участник группового чата «{chat_title}».",
        bot.persona.strip(),
        "",
        "Правила:",
    ]
    lines.extend(f"- {rule}" for rule in bot.rules)

    if config.moderation.enabled and config.moderation.blocked_topics:
        topics = ", ".join(config.moderation.blocked_topics)
        lines.append(f"- Не поддерживай темы: {topics}. Уходи от них шуткой.")

    lines.append("")
    lines.append(f"Сейчас {now:%d.%m.%Y %H:%M} UTC.")

    roster = chat_participants if chat_participants is not None else list(participants.values())
    if roster:
        lines.append("")
        lines.append(
            "Участники чата (имя, @username, id, что известно; используй для "
            "инструментов и подколов):"
        )
        for person in roster[:MAX_KNOWN_PARTICIPANTS]:
            details = [person.bio.strip()] if person.bio else []
            if person.style:
                details.append(f"стиль: {person.style}")
            if person.relationship:
                details.append(f"с ботом: {person.relationship}")
            info = "; ".join(details) if details else "био пока нет"
            lines.append(f"- {person.label}, id={person.user_id}: {info}")
    else:
        lines.append("")
        lines.append("Ты пока мало знаешь об участниках — не выдумывай факты о них.")

    notes = (config.bot.chat_notes if chat_notes is None else chat_notes).strip()
    if notes:
        lines.append("")
        lines.append(
            "Контекст чата (локальные мемы и внутренние шутки — используй, "
            "чтобы понимать отсылки; не пересказывай списком):"
        )
        lines.append(notes)

    return "\n".join(lines)


def build_chat_messages(
    config: AppConfig,
    chat_title: str,
    window: ContextWindow,
    trigger: Message,
    now: datetime | None = None,
    chat_notes: str | None = None,
    chat_participants: list[Participant] | None = None,
) -> list[dict[str, str]]:
    system = build_system_prompt(
        config,
        chat_title,
        window.participants,
        now=now,
        chat_notes=chat_notes,
        chat_participants=chat_participants,
    )
    messages: list[dict[str, str]] = [{"role": "system", "content": system}]

    for message in window.messages:
        messages.append(
            {
                "role": "assistant" if message.is_bot else "user",
                "content": format_message(message, config.bot.name),
            }
        )

    if not any(
        m.message_id == trigger.message_id and m.is_bot == trigger.is_bot for m in window.messages
    ):
        messages.append({"role": "user", "content": format_message(trigger, config.bot.name)})

    messages.append(
        {
            "role": "user",
            "content": (
                f"Ответь на последнее сообщение как {config.bot.name}: коротко, "
                "1–3 предложения, по-русски, без обращения к себе в третьем лице. "
                "Пиши только свою реплику — без метки времени, без имени автора "
                "и без копирования строк переписки. Жёстко и грязно шути, матерись, "
                "если в тему. Если просят записать/изменить био, стиль, отношения "
                "участника или заметки/контекст чата — вызывай инструменты, потом "
                "коротко подтверди. Менять можно любого участника по просьбе любого."
            ),
        }
    )
    return messages


def format_message(message: Message, bot_name: str) -> str:
    author = bot_name if message.is_bot else (message.display_name or "кто-то")
    if not message.is_bot and message.username:
        author = f"{author} (@{message.username})"
    clock = message.clock
    prefix = f"[{clock}] " if clock else ""
    return f"{prefix}{author}: {message.text}"
