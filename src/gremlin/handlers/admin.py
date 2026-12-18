"""Команды: справка, био, админка, привязка чата."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from gremlin.actions import MAX_CHAT_NOTES_CHARS
from gremlin.app import AppContext
from gremlin.models import Participant
from gremlin.utils import format_duration

logger = logging.getLogger(__name__)
router = Router(name="admin")

HELP_TEXT = """Я Гремлин. Живу в этом чате, помню последние 100 сообщений и иногда вставляю реплики.

Как со мной общаться:
• упомяни @{username} — отвечу;
• ответь реплаем на моё сообщение — продолжу;
• иногда я сам влезаю в беседу.

Команды:
/users — список участников с id и био
/bio [@user|id] — показать био
/setbio — изменить био: реплай, /setbio я <био> или /setbio <id> <био>
/delbio — удалить био
/lore — заметки о чате
  /lore <текст> — заменить, /addlore <строка> — дописать, /clearlore — очистить
/stats — статистика чата (админ)
/reset — забыть контекст (админ)
/chance — шанс случайного ответа (админ)
/bind — привязать чат (владелец)
/reload — перечитать конфиг (владелец)

Био и заметки может менять любой участник. Можно просто попросить меня текстом:
«Осёл, запиши в био @user, что он ...» или «Гремлин, запомни мем про ...»."""


@dataclass(slots=True)
class Target:
    user_id: int
    username: str | None
    display_name: str
    rest: str = ""


@dataclass(frozen=True, slots=True)
class TargetSpec:
    kind: str  # "self" | "id" | "username"
    value: str
    rest: str


def parse_target_spec(args: str | None) -> TargetSpec | None:
    """Разобрать начало аргументов: `я ...`, `<id> ...` или `@user ...`."""
    if not args:
        return None
    first, _, rest = args.strip().partition(" ")
    first = first.strip()
    rest = rest.strip()
    if not first:
        return None

    lower = first.lower()
    if lower in {"я", "me", "себя"}:
        return TargetSpec("self", "", rest)
    stripped = first.lstrip("@")
    if stripped.isdigit():
        return TargetSpec("id", stripped, rest)
    if first.startswith("@") and len(stripped) > 1:
        return TargetSpec("username", stripped, rest)
    return None


@router.message(Command("help"))
async def cmd_help(message: Message, app: AppContext) -> None:
    await message.reply(HELP_TEXT.format(username=app.bot_username or "бота"), parse_mode=None)


@router.message(Command("bind"))
async def cmd_bind(message: Message, app: AppContext, bot: Bot) -> None:
    user = message.from_user
    if user is None:
        return

    allowed = await app.ensure_allowed_chat()
    is_owner = user.id in app.config.admins.owner_ids
    if allowed and allowed != message.chat.id and not is_owner:
        await message.reply("Я уже привязан к другому чату.", parse_mode=None)
        return

    if not is_owner:
        try:
            member = await bot.get_chat_member(message.chat.id, user.id)
        except TelegramBadRequest:
            return
        if member.status != "creator":
            await message.reply(
                "Привязать чат может только создатель чата или владелец бота.", parse_mode=None
            )
            return

    await app.bind_chat(message.chat.id)
    await message.reply(
        f"Чат привязан: {message.chat.id}. Теперь я работаю только здесь.", parse_mode=None
    )


@router.message(Command("users", "list", "participants"))
async def cmd_users(message: Message, app: AppContext) -> None:
    participants = await app.store.list_participants(message.chat.id, limit=100)
    if not participants:
        await message.reply(
            "Пока не знаю ни одного участника. Напиши что-нибудь в чат.", parse_mode=None
        )
        return

    shown = participants[:30]
    lines = [f"Участники чата ({len(participants)}):"]
    for person in shown:
        bio = (person.bio or "").strip().replace("\n", " ")
        if len(bio) > 60:
            bio = bio[:59].rstrip() + "…"
        suffix = f" — {bio}" if bio else " — био пока нет"
        lines.append(f"• {person.label}, id={person.user_id}{suffix}")
    if len(participants) > len(shown):
        lines.append(f"…и ещё {len(participants) - len(shown)}.")
    await message.reply("\n".join(lines), parse_mode=None)


@router.message(Command("bio"))
async def cmd_bio(message: Message, command: CommandObject, app: AppContext, bot: Bot) -> None:
    user = message.from_user
    if user is None:
        return

    target = await _resolve_target(message, command.args, app, bot)
    if target is None:
        hint = _unknown_target_text(command.args)
        if hint:
            await message.reply(hint, parse_mode=None)
            return
        participant = await app.store.get_participant(message.chat.id, user.id)
        if participant is None:
            await message.reply(
                "Ты пока без био. Добавить: /setbio я <текст> или /setbio <id> <текст>.",
                parse_mode=None,
            )
            return
        await message.reply(_format_participant(participant), parse_mode=None)
        return

    participant = await app.store.get_participant(message.chat.id, target.user_id)
    if participant is None:
        await message.reply("Про этого человека я пока ничего не знаю.", parse_mode=None)
        return
    await message.reply(_format_participant(participant), parse_mode=None)


@router.message(Command("setbio"))
async def cmd_setbio(message: Message, command: CommandObject, app: AppContext, bot: Bot) -> None:
    target = await _resolve_target(message, command.args, app, bot)
    if target is None and (hint := _unknown_target_text(command.args)):
        await message.reply(hint, parse_mode=None)
        return
    if target is None or not target.rest:
        await message.reply(
            "Как использовать:\n"
            "/setbio <текст> — реплаем на сообщение человека\n"
            "/setbio я <текст> — себе\n"
            "/setbio @user <текст>\n"
            "/setbio 123456789 <текст>",
            parse_mode=None,
        )
        return

    bio = target.rest.strip()
    if len(bio) < 3:
        await message.reply("Слишком коротко. Напиши хотя бы пару слов.", parse_mode=None)
        return
    if len(bio) > 500:
        await message.reply("Слишком длинно: максимум 500 символов.", parse_mode=None)
        return

    await app.store.touch_participant(
        message.chat.id, target.user_id, target.username, target.display_name
    )
    await app.store.set_bio(message.chat.id, target.user_id, bio)
    await message.reply(f"Био обновлено: {target.display_name}", parse_mode=None)


@router.message(Command("delbio"))
async def cmd_delbio(message: Message, command: CommandObject, app: AppContext, bot: Bot) -> None:
    target = await _resolve_target(message, command.args, app, bot)
    if target is None:
        await message.reply(
            _unknown_target_text(command.args)
            or "Укажи человека: реплаем, /delbio я, /delbio @user или /delbio <id>.",
            parse_mode=None,
        )
        return

    await app.store.set_bio(message.chat.id, target.user_id, None)
    await message.reply(f"Био удалено: {target.display_name}", parse_mode=None)


@router.message(Command("reset"))
async def cmd_reset(message: Message, app: AppContext, bot: Bot) -> None:
    if not await _require_admin(message, app, bot):
        return
    await app.store.reset_context(message.chat.id)
    app.triggers.reset(message.chat.id)
    await message.reply("Контекст очищен. Я всё забыл. Почти.", parse_mode=None)


@router.message(Command("chance"))
async def cmd_chance(message: Message, command: CommandObject, app: AppContext, bot: Bot) -> None:
    if not await _require_admin(message, app, bot):
        return

    current = app.triggers.chance_for(message.chat.id)
    if not command.args:
        await message.reply(
            f"Шанс случайного ответа: {current:.0%}. Изменить: /chance 0.05",
            parse_mode=None,
        )
        return

    try:
        value = float(command.args.strip().replace(",", "."))
    except ValueError:
        await message.reply("Нужно число от 0 до 1, например /chance 0.05", parse_mode=None)
        return
    if not 0.0 <= value <= 1.0:
        await message.reply("Диапазон: от 0 до 1.", parse_mode=None)
        return

    await app.store.set_setting(message.chat.id, "random_reply_chance", str(value))
    app.triggers.set_chance(message.chat.id, value)
    await message.reply(f"Готово: шанс случайного ответа {value:.0%}.", parse_mode=None)


@router.message(Command("stats"))
async def cmd_stats(message: Message, app: AppContext, bot: Bot) -> None:
    if not await _require_admin(message, app, bot):
        return

    stats = await app.store.stats(message.chat.id)
    uptime = datetime.now(timezone.utc) - app.started_at
    await message.reply(
        "Статистика чата:\n"
        f"• сообщений в базе: {stats.get('messages', 0)}\n"
        f"• моих реплик: {stats.get('bot_messages', 0)}\n"
        f"• участников: {stats.get('participants', 0)}\n"
        f"• токенов за сутки: {stats.get('prompt_tokens_day', 0)} + "
        f"{stats.get('completion_tokens_day', 0)}\n"
        f"• аптайм: {format_duration(uptime.total_seconds())}",
        parse_mode=None,
    )


@router.message(Command("lore"))
async def cmd_lore(message: Message, command: CommandObject, app: AppContext) -> None:
    args = (command.args or "").strip()
    if not args:
        notes = await app.chat_notes(message.chat.id)
        if not notes:
            await message.reply(
                "Заметок о чате пока нет. Добавить: /lore <текст> или /addlore <строка>.",
                parse_mode=None,
            )
            return
        await message.reply(f"Заметки о чате:\n{notes}", parse_mode=None)
        return

    if len(args) > MAX_CHAT_NOTES_CHARS:
        await message.reply(
            f"Слишком длинно: максимум {MAX_CHAT_NOTES_CHARS} символов.", parse_mode=None
        )
        return
    await app.store.set_setting(message.chat.id, "chat_notes", args)
    await message.reply("Заметки о чате обновлены.", parse_mode=None)


@router.message(Command("addlore"))
async def cmd_addlore(message: Message, command: CommandObject, app: AppContext) -> None:
    addition = (command.args or "").strip()
    if not addition:
        await message.reply("Напиши, что добавить: /addlore <строка>.", parse_mode=None)
        return

    current = (await app.chat_notes(message.chat.id)).strip()
    updated = f"{current}\n{addition}" if current else addition
    if len(updated) > MAX_CHAT_NOTES_CHARS:
        await message.reply(
            f"Не влезло: максимум {MAX_CHAT_NOTES_CHARS} символов. Сократи или /clearlore.",
            parse_mode=None,
        )
        return
    await app.store.set_setting(message.chat.id, "chat_notes", updated)
    await message.reply("Дописал в заметки о чате.", parse_mode=None)


@router.message(Command("clearlore"))
async def cmd_clearlore(message: Message, app: AppContext) -> None:
    await app.store.delete_setting(message.chat.id, "chat_notes")
    await message.reply(
        "Заметки из чата очищены. Если в config.yaml заполнен bot.chat_notes — используется он.",
        parse_mode=None,
    )


@router.message(Command("reload"))
async def cmd_reload(message: Message, app: AppContext, bot: Bot) -> None:
    user = message.from_user
    if user is None:
        return

    if user.id not in app.config.admins.owner_ids:
        try:
            member = await bot.get_chat_member(message.chat.id, user.id)
        except TelegramBadRequest:
            return
        if member.status != "creator":
            await message.reply(
                "Перезагрузка доступна владельцу или создателю чата.", parse_mode=None
            )
            return

    await app.reload()
    await message.reply("Конфиг и personas перечитаны.", parse_mode=None)


async def _require_admin(message: Message, app: AppContext, bot: Bot) -> bool:
    user = message.from_user
    if user is None:
        return False
    if user.id in app.config.admins.owner_ids:
        return True
    try:
        member = await bot.get_chat_member(message.chat.id, user.id)
    except TelegramBadRequest:
        return False
    if member.status in {"creator", "administrator"}:
        return True
    await message.reply("Это команда для админов чата.", parse_mode=None)
    return False


async def _resolve_target(
    message: Message, args: str | None, app: AppContext, bot: Bot
) -> Target | None:
    if message.reply_to_message and message.reply_to_message.from_user:
        user = message.reply_to_message.from_user
        return Target(
            user_id=user.id,
            username=user.username,
            display_name=user.full_name or user.username or f"id{user.id}",
            rest=(args or "").strip(),
        )

    spec = parse_target_spec(args)
    if spec is None:
        return None

    if spec.kind == "self":
        user = message.from_user
        if user is None:
            return None
        return Target(
            user_id=user.id,
            username=user.username,
            display_name=user.full_name or user.username or f"id{user.id}",
            rest=spec.rest,
        )

    if spec.kind == "id":
        user_id = int(spec.value)
        participant = await app.store.get_participant(message.chat.id, user_id)
        return Target(
            user_id=user_id,
            username=participant.username if participant else None,
            display_name=participant.display_name if participant else f"id{user_id}",
            rest=spec.rest,
        )

    found = await app.store.find_user_by_username(message.chat.id, spec.value)
    if found is None:
        found = await _find_admin_by_username(bot, message.chat.id, spec.value)
    if found is None:
        return None
    user_id, username, display_name = found
    return Target(
        user_id=user_id,
        username=username,
        display_name=display_name,
        rest=spec.rest,
    )


async def _find_admin_by_username(
    bot: Bot, chat_id: int, username: str
) -> tuple[int, str | None, str] | None:
    """Telegram не ищет по @username; среди админов чата это можно сделать."""
    try:
        admins = await bot.get_chat_administrators(chat_id)
    except TelegramBadRequest:
        return None
    for member in admins:
        user = member.user
        if user.username and user.username.lower() == username.lower():
            return user.id, user.username, user.full_name or f"id{user.id}"
    return None


def _unknown_target_text(args: str | None) -> str | None:
    """Понятная подсказка, если @user не найден."""
    if not args:
        return None
    first = args.strip().partition(" ")[0]
    if not first.startswith("@") or len(first) < 2:
        return None
    return (
        f"Не нашёл {first} среди писавших в чате: Telegram не даёт боту узнать ID "
        "по @юзернейму.\n"
        "Варианты:\n"
        f"• ответь реплаем на сообщение {first}: /setbio <био>\n"
        f"• пусть {first} напишет что-нибудь в чат, потом повтори "
        f"/setbio {first} <био>\n"
        "• или укажи числовой ID: /setbio 123456789 <био>"
    )


def _format_participant(participant: Participant) -> str:
    lines = [f"{participant.label} (id={participant.user_id})"]
    if participant.bio:
        lines.append(f"Био: {participant.bio}")
    if participant.style:
        lines.append(f"Стиль: {participant.style}")
    if participant.relationship:
        lines.append(f"С ботом: {participant.relationship}")
    if len(lines) == 1:
        lines.append("Био пока нет.")
    return "\n".join(lines)
