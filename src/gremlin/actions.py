"""Инструменты (function calling) для правок био и заметок чата из диалога."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from gremlin.models import Participant

if TYPE_CHECKING:
    from gremlin.app import AppContext
    from gremlin.repositories import Store

logger = logging.getLogger(__name__)

MAX_CHAT_NOTES_CHARS = 4000
MAX_BIO_CHARS = 500
MAX_PROFILE_FIELD_CHARS = 300

ToolExecutor = Callable[[str, str], Awaitable[str]]

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "remember_fact",
            "description": (
                "Запомнить факт, мем или историю, которую просят записать. Главный "
                "инструмент для любых просьб «запомни / запиши / сохрани, что …»: "
                "о себе, о другом участнике, о третьем лице или о чате. Сервер сам "
                "положит факт в био участника или в заметки чата. Передавай факт "
                "дословно, не переформулируй и не привязывай незнакомых людей к "
                "похожим участникам."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {
                        "type": "string",
                        "description": (
                            "Факт дословно, как сказал человек: например, "
                            "«срал в кадык» или «Рамазан сын Натальи»."
                        ),
                    },
                    "subject": {
                        "type": "string",
                        "description": (
                            "О ком факт: «я» — автор сообщения, @username или id "
                            "участника, либо имя человека (например, «Рамазан»)."
                        ),
                    },
                },
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_participant",
            "description": (
                "Записать или изменить информацию об участнике чата ИЗ СПИСКА: "
                "био/биографию/историю, стиль общения или отношение к боту. "
                "Вызывай, когда просят запомнить/записать/изменить данные о "
                "ком-то из участников (менять можно любого) или о себе («я»). "
                "Для людей, которых нет в списке участников, и для мемов "
                "используй add_chat_note."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {
                        "type": "string",
                        "description": (
                            "Кого менять: user_id числом, @username или имя/ник из списка "
                            "участников. «я» — автор сообщения."
                        ),
                    },
                    "bio": {
                        "type": "string",
                        "description": "Новое био / биография / история участника",
                    },
                    "style": {
                        "type": "string",
                        "description": "Стиль общения или характер участника",
                    },
                    "relationship": {
                        "type": "string",
                        "description": "Отношения участника с ботом или его роль в чате",
                    },
                },
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_chat_note",
            "description": (
                "Дописать факт, локальный мем, историю или контекст в общие заметки чата. "
                "Вызывай на просьбы «запомни/запиши/добавь», если факт про чат, мем, "
                "третье лицо или человека, которого нет в списке участников."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "note": {
                        "type": "string",
                        "description": "Текст заметки, который нужно дописать",
                    }
                },
                "required": ["note"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_chat_notes",
            "description": (
                "Полностью заменить общие заметки чата (если просят переписать или удалить всё). "
                "Пустой текст очищает заметки."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "Новый полный текст заметок чата; пустая строка — очистить",
                    }
                },
                "required": ["text"],
            },
        },
    },
]


class ToolError(ValueError):
    """Понятная модели ошибка выполнения инструмента."""


class ParticipantNotFoundError(ToolError):
    """Участник с таким именем/ником не найден в списке."""


class ParticipantAmbiguousError(ToolError):
    """Под имя подходит несколько участников."""


def make_tool_executor(app: AppContext, chat_id: int, sender_id: int) -> ToolExecutor:
    async def execute(name: str, arguments: str) -> str:
        return await run_tool(app, chat_id, sender_id, name, arguments)

    return execute


async def run_tool(app: AppContext, chat_id: int, sender_id: int, name: str, arguments: Any) -> str:
    args = _parse_args(arguments)
    if args is None:
        return "ERROR: аргументы инструмента должны быть JSON-объектом"
    try:
        if name == "remember_fact":
            return await _remember_fact(app, chat_id, sender_id, args)
        if name == "update_participant":
            return await _update_participant(app, chat_id, sender_id, args)
        if name == "add_chat_note":
            return await _add_chat_note(app, chat_id, args)
        if name == "set_chat_notes":
            return await _set_chat_notes(app, chat_id, args)
        return f"ERROR: неизвестный инструмент {name}"
    except ToolError as exc:
        return f"ERROR: {exc}"
    except Exception as exc:  # noqa: BLE001 - ошибка уходит модели, процесс не падает
        logger.exception("tool %s failed", name)
        return f"ERROR: сбой выполнения {type(exc).__name__}"


def _parse_args(arguments: Any) -> dict[str, Any] | None:
    if isinstance(arguments, dict):
        return arguments
    if not arguments:
        return {}
    try:
        data = json.loads(arguments)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


async def resolve_participant(
    store: Store, chat_id: int, sender_id: int, target: str
) -> Participant:
    raw = target.strip()
    if not raw:
        raise ToolError("не указан участник")

    low = raw.casefold()
    if low in {"я", "меня", "мне", "себя", "me", "self"}:
        participant = await store.get_participant(chat_id, sender_id)
        if participant is None:
            await store.touch_participant(chat_id, sender_id, None, f"id{sender_id}")
            participant = await store.get_participant(chat_id, sender_id)
        if participant is None:
            raise ToolError("не нашёл автора сообщения в списке участников")
        return participant

    id_match = re.fullmatch(r"@?(\d{4,})", raw)
    if id_match:
        user_id = int(id_match.group(1))
        participant = await store.get_participant(chat_id, user_id)
        if participant is None:
            await store.touch_participant(chat_id, user_id, None, f"id{user_id}")
            participant = await store.get_participant(chat_id, user_id)
        if participant is None:
            raise ToolError(f"не удалось завести участника с id={user_id}")
        return participant

    participants = await store.list_participants(chat_id, limit=500)
    clean = raw.lstrip("@").strip()
    clean_low = clean.casefold()

    for participant in participants:
        if participant.username and participant.username.casefold() == clean_low:
            return participant
    for participant in participants:
        if participant.display_name.casefold() == raw.casefold():
            return participant

    if len(clean_low) >= 2:
        matches = [
            participant
            for participant in participants
            if (participant.username and clean_low in participant.username.casefold())
            or clean_low in participant.display_name.casefold()
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            names = ", ".join(f"{p.label} (id={p.user_id})" for p in matches[:5])
            raise ParticipantAmbiguousError(
                f"неоднозначный участник «{raw}»: подходит {names}. Уточни id или @username."
            )

    names = ", ".join(f"{p.label} (id={p.user_id})" for p in participants[:12]) or "никого"
    raise ParticipantNotFoundError(f"участник «{raw}» не найден. Известные участники: {names}")


async def _remember_fact(
    app: AppContext, chat_id: int, sender_id: int, args: dict[str, Any]
) -> str:
    fact = str(args.get("fact") or "").strip()
    if not fact:
        raise ToolError("пустой факт")
    if len(fact) > MAX_BIO_CHARS:
        raise ToolError(f"слишком длинный факт: максимум {MAX_BIO_CHARS} символов")
    subject = str(args.get("subject") or "").strip()

    participant: Participant | None = None
    if subject:
        try:
            participant = await resolve_participant(app.store, chat_id, sender_id, subject)
        except (ParticipantNotFoundError, ParticipantAmbiguousError):
            participant = None
    elif fact.casefold().startswith(("я ", "меня ", "мне ", "себя ", "обо мне ")):
        participant = await resolve_participant(app.store, chat_id, sender_id, "я")

    if participant is not None:
        existing = (participant.bio or "").strip()
        if fact.casefold() in existing.casefold():
            return f"OK: у участника {participant.label} это уже есть в био."
        combined = f"{existing}; {fact}" if existing else fact
        bio = combined[:MAX_BIO_CHARS]
        await app.store.upsert_participant(
            chat_id=chat_id,
            user_id=participant.user_id,
            username=participant.username,
            display_name=participant.display_name,
            bio=bio,
        )
        return f"OK: у участника {participant.label} (id={participant.user_id}) записано в био."

    note = fact
    if subject and subject.casefold() not in fact.casefold():
        note = f"{subject}: {fact}"
    await _add_chat_note(app, chat_id, {"note": note})
    return "OK: факт сохранён в заметках чата."


async def _update_participant(
    app: AppContext, chat_id: int, sender_id: int, args: dict[str, Any]
) -> str:
    target = str(args.get("target") or "").strip()

    limits = (
        ("bio", MAX_BIO_CHARS),
        ("style", MAX_PROFILE_FIELD_CHARS),
        ("relationship", MAX_PROFILE_FIELD_CHARS),
    )
    updates: dict[str, str] = {}
    for field, limit in limits:
        raw_value = args.get(field)
        if raw_value is None:
            continue
        value = str(raw_value).strip()
        if not value:
            continue
        if len(value) > limit:
            raise ToolError(f"слишком длинное поле {field}: максимум {limit} символов")
        updates[field] = value

    if not updates:
        raise ToolError("не указано, что изменить (bio, style или relationship)")

    try:
        participant = await resolve_participant(app.store, chat_id, sender_id, target)
    except ParticipantNotFoundError:
        # Незнакомый человек (третье лицо, которого нет в чате): сохраняем как
        # заметку чата, чтобы «запомни про X» не терялось.
        if not target:
            raise ToolError("не указан участник") from None
        details: list[str] = []
        if "bio" in updates:
            details.append(updates["bio"])
        if "style" in updates:
            details.append(f"стиль: {updates['style']}")
        if "relationship" in updates:
            details.append(f"отношение: {updates['relationship']}")
        note = f"{target}: {'; '.join(details)}"
        await _add_chat_note(app, chat_id, {"note": note})
        return f"OK: участник «{target}» не найден в списке, но факт сохранён в заметках чата."

    await app.store.upsert_participant(
        chat_id=chat_id,
        user_id=participant.user_id,
        username=participant.username,
        display_name=participant.display_name,
        bio=updates.get("bio"),
        style=updates.get("style"),
        relationship=updates.get("relationship"),
    )
    changed = ", ".join(updates)
    return f"OK: у участника {participant.label} (id={participant.user_id}) обновлено: {changed}."


async def _add_chat_note(app: AppContext, chat_id: int, args: dict[str, Any]) -> str:
    note = str(args.get("note") or "").strip()
    if not note:
        raise ToolError("пустая заметка")
    if len(note) > 1000:
        raise ToolError("слишком длинная заметка: максимум 1000 символов")

    current = (await _current_notes(app, chat_id)).strip()
    updated = f"{current}\n{note}" if current else note
    if len(updated) > MAX_CHAT_NOTES_CHARS:
        raise ToolError(
            f"заметки не влезают: максимум {MAX_CHAT_NOTES_CHARS} символов. "
            "Сократи или замени через set_chat_notes."
        )
    await app.store.set_setting(chat_id, "chat_notes", updated)
    return "OK: заметка добавлена в контекст чата."


async def _set_chat_notes(app: AppContext, chat_id: int, args: dict[str, Any]) -> str:
    text = str(args.get("text") or "").strip()
    if len(text) > MAX_CHAT_NOTES_CHARS:
        raise ToolError(f"слишком длинные заметки: максимум {MAX_CHAT_NOTES_CHARS} символов")
    if text:
        await app.store.set_setting(chat_id, "chat_notes", text)
        return "OK: заметки чата заменены."
    await app.store.delete_setting(chat_id, "chat_notes")
    return "OK: заметки чата очищены (если в конфиге есть заметки — используются они)."


async def _current_notes(app: AppContext, chat_id: int) -> str:
    raw = await app.store.get_setting(chat_id, "chat_notes")
    if raw:
        return raw
    return app.config.bot.chat_notes
