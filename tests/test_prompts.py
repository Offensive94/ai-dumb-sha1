from __future__ import annotations

from datetime import datetime, timezone

from gremlin.config import AppConfig, BotConfig, ModerationConfig
from gremlin.context import ContextWindow
from gremlin.models import Message, Participant
from gremlin.prompts import (
    build_chat_messages,
    build_system_prompt,
    format_message,
    wants_memory_update,
)


def _message(message_id: int, text: str, *, user_id: int = 1, is_bot: bool = False) -> Message:
    return Message(
        id=message_id,
        chat_id=100,
        message_id=message_id,
        user_id=user_id,
        username="vasya" if not is_bot else "gremlin_bot",
        display_name="Вася" if not is_bot else "Гремлин",
        text=text,
        is_bot=is_bot,
        created_at="2026-12-19 12:34:56",
    )


def _config() -> AppConfig:
    return AppConfig(
        bot=BotConfig(
            name="Гремлин",
            persona="Ты саркастичный гремлин.",
            rules=["Отвечай коротко."],
        ),
        moderation=ModerationConfig(blocked_topics=["политика"]),
    )


def test_system_prompt_contains_persona_rules_and_bio() -> None:
    participant = Participant(
        chat_id=100,
        user_id=1,
        username="vasya",
        display_name="Вася",
        bio="Разработчик",
        style="сарказм",
        relationship="спорит с ботом",
    )

    prompt = build_system_prompt(
        _config(),
        "Тестовый чат",
        {1: participant},
        now=datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc),
    )

    assert "Тестовый чат" in prompt
    assert "саркастичный гремлин" in prompt
    assert "Отвечай коротко." in prompt
    assert "Разработчик" in prompt
    assert "сарказм" in prompt
    assert "политика" in prompt


def test_system_prompt_without_participants() -> None:
    prompt = build_system_prompt(_config(), "Чат", {})

    assert "не выдумывай факты" in prompt.lower()


def test_system_prompt_includes_chat_notes_override() -> None:
    prompt = build_system_prompt(
        _config(),
        "Чат",
        {},
        chat_notes="Микроволновка — локальный мем; Петя боится собак.",
    )

    assert "Микроволновка — локальный мем" in prompt
    assert "Контекст чата" in prompt


def test_system_prompt_uses_chat_notes_from_config() -> None:
    config = _config()
    config.bot.chat_notes = "Локальная шутка про лопату."

    prompt = build_system_prompt(config, "Чат", {})

    assert "Локальная шутка про лопату" in prompt


def test_system_prompt_skips_empty_chat_notes() -> None:
    prompt = build_system_prompt(_config(), "Чат", {}, chat_notes="   ")

    assert "Контекст чата" not in prompt


def test_system_prompt_lists_all_chat_participants_for_tools() -> None:
    roster = [
        Participant(chat_id=100, user_id=1, username="vasya", display_name="Вася", bio="сварщик"),
        Participant(chat_id=100, user_id=2, username=None, display_name="Петя"),
    ]

    prompt = build_system_prompt(_config(), "Чат", {}, chat_participants=roster)

    assert "Вася (@vasya), id=1" in prompt
    assert "сварщик" in prompt
    assert "Петя, id=2" in prompt
    assert "био пока нет" in prompt


def test_format_message() -> None:
    line = format_message(_message(1, "привет"), "Гремлин")

    assert line == "[12:34] Вася (@vasya): привет"


def test_build_chat_messages_roles_and_trigger() -> None:
    window = ContextWindow(
        messages=[_message(1, "привет"), _message(2, "ответ", is_bot=True)],
        participants={},
    )
    trigger = _message(3, "а что думаешь?")

    messages = build_chat_messages(_config(), "Чат", window, trigger)

    assert messages[0]["role"] == "system"
    assert messages[1] == {"role": "user", "content": "[12:34] Вася (@vasya): привет"}
    assert messages[2]["role"] == "assistant"
    assert "а что думаешь?" in messages[3]["content"]
    assert messages[-1]["role"] == "user"
    assert "Ответь на последнее сообщение" in messages[-1]["content"]


def test_trigger_not_duplicated() -> None:
    trigger = _message(1, "привет")
    window = ContextWindow(messages=[trigger], participants={})

    messages = build_chat_messages(_config(), "Чат", window, trigger)

    assert sum("привет" in m["content"] for m in messages) == 1


def test_wants_memory_update_detection() -> None:
    assert wants_memory_update("осёл запомни что я срал в кадык")
    assert wants_memory_update("запиши в био Таира что он сын бляди")
    assert wants_memory_update("добавь в заметки чата мем про лопату")
    assert wants_memory_update("/lore шутка")
    assert not wants_memory_update("осёл привет")
    assert not wants_memory_update("кто такой Таир?")


def test_old_template_bot_replies_are_filtered_from_history() -> None:
    window = ContextWindow(
        messages=[
            _message(1, "осёл иди нахуй"),
            _message(
                2,
                "Сам иди нахуй, долбаёб. Что тебе нужно-то, кроме как спамить одно и то же?",
                is_bot=True,
            ),
            _message(3, "нормальная шутка", is_bot=True),
        ],
        participants={},
    )
    trigger = _message(4, "а теперь по делу")

    messages = build_chat_messages(_config(), "Чат", window, trigger)

    assistant_texts = [m["content"] for m in messages if m["role"] == "assistant"]
    assert len(assistant_texts) == 1
    assert assistant_texts[0].endswith("Гремлин: нормальная шутка")


def test_memory_request_adds_tool_hint_to_final_instruction() -> None:
    trigger = _message(1, "осёл запомни что я срал в кадык")
    window = ContextWindow(messages=[trigger], participants={})

    messages = build_chat_messages(_config(), "Чат", window, trigger)

    assert "обязательно вызови" in messages[-1]["content"]
    assert "remember_fact" in messages[-1]["content"]


def test_regular_message_has_no_memory_hint() -> None:
    trigger = _message(1, "осёл привет")
    window = ContextWindow(messages=[trigger], participants={})

    messages = build_chat_messages(_config(), "Чат", window, trigger)

    assert "В этом сообщении просят запомнить" not in messages[-1]["content"]
