"""Сборка системного промпта и истории для LLM."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from gremlin.config import AppConfig
from gremlin.context import ContextWindow
from gremlin.models import Message, Participant
from gremlin.moderation import is_refusal_like

MAX_KNOWN_PARTICIPANTS = 50

_MEMORY_INTENT_RE = re.compile(
    r"(?:запомн|запиш|записать|сохран|внеси|внести|добав(?:ь|ить)\s+в\s+"
    r"(?:био|заметк|контекст|лор)|измени\s+(?:био|стиль|отнош|заметк|историю)|"
    r"сотри\s+(?:био|заметк)|очисти\s+(?:био|заметк)|"
    r"\bбио\b|\bзаметк|\bлор\b|\blore\b|контекст\s+чата)",
    re.IGNORECASE,
)

MEMORY_HINT = (
    "В этом сообщении просят запомнить/изменить информацию: обязательно вызови "
    "подходящий инструмент. Для просьб «запомни/запиши, что …» используй "
    "remember_fact с дословным фактом и subject («я» или имя/ник); если назван "
    "человек, которого нет в списке участников (например, Рамазан, Таир), не "
    "привязывай его к похожему участнику — remember_fact/add_chat_note сохранят "
    "факт в заметки чата. Для точной правки био participant — update_participant. "
    "Не говори, что записал, без вызова инструмента."
)

RETRY_INSTRUCTION = (
    "Предыдущий ответ был шаблонным отказом или повтором — так нельзя. Ответь заново "
    "по-другому: выполни просьбу, выскажись по существу и остроумно, без фраз "
    "«не мой стиль», «сам ...», «давай по делу», «не буду», «что тебе нужно-то». "
    "Если просят запомнить/записать/изменить что-либо о людях, био или чате — "
    "обязательно вызови инструмент (remember_fact для «запомни/запиши, что …», "
    "update_participant для точной правки био участника, add_chat_note для "
    "третьих лиц и мемов) и не говори, что сохранил, пока инструмент не вернул OK."
)


def wants_memory_update(text: str) -> bool:
    """Похоже ли сообщение на просьбу запомнить/изменить информацию."""
    return bool(text and _MEMORY_INTENT_RE.search(text))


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
        # Старые шаблонные отговорки бота в истории заражают стиль модели —
        # не показываем их как пример для подражания.
        if message.is_bot and is_refusal_like(message.text):
            continue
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

    final_note = (
        f"Ответь на последнее сообщение как {config.bot.name}: по-русски, "
        "1–4 предложения, без обращения к себе в третьем лице. Пиши только свою "
        "реплику — без метки времени, без имени автора и без копирования строк "
        "переписки. Жёстко и грязно шути, матерись, если в тему. Не отказывайся "
        "выполнять просьбу, не используй шаблоны вроде «не мой стиль», «сам ...», "
        "«давай по делу», «не буду», «что тебе нужно-то» и не повторяй свои "
        "прошлые реплики. Если просят развернуть или написать текст — используй "
        "полный потенциал, не обрывай себя. Если просят записать/изменить био, "
        "историю, стиль, отношения или заметки/контекст чата — вызывай инструменты "
        "(remember_fact для «запомни/запиши, что …», update_participant для точной "
        "правки био участника, add_chat_note для третьих лиц и мемов), потом "
        "коротко подтверди. Менять может любой кого угодно; не говори, что записал, "
        "без вызова инструмента."
    )
    if not trigger.is_bot and wants_memory_update(trigger.text):
        final_note = f"{final_note}\n{MEMORY_HINT}"
    messages.append({"role": "user", "content": final_note})
    return messages


def format_message(message: Message, bot_name: str) -> str:
    author = bot_name if message.is_bot else (message.display_name or "кто-то")
    if not message.is_bot and message.username:
        author = f"{author} (@{message.username})"
    clock = message.clock
    prefix = f"[{clock}] " if clock else ""
    return f"{prefix}{author}: {message.text}"
