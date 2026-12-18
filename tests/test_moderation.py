from __future__ import annotations

import random

from gremlin.moderation import (
    claims_saved,
    clean_reply,
    is_refusal_like,
    is_repetitive,
    pick_fallback,
)


def test_strips_bot_prefix() -> None:
    assert clean_reply("Гремлин: привет", bot_name="Гремлин", max_chars=900) == "привет"
    assert clean_reply("Бот — ну ты понял", bot_name="Гремлин", max_chars=900) == "ну ты понял"


def test_strips_timestamp_prefix() -> None:
    assert (
        clean_reply("[22:52] Иди уже спать, утро будет тяжелым.", bot_name="Гремлин", max_chars=900)
        == "Иди уже спать, утро будет тяжелым."
    )


def test_strips_timestamp_and_bot_prefix() -> None:
    assert (
        clean_reply(
            "[22:57] Гремлин: Не буду я в чужое био лезть.", bot_name="Гремлин", max_chars=900
        )
        == "Не буду я в чужое био лезть."
    )


def test_drops_echoed_transcript_line() -> None:
    text = "[23:00] leet (@snanssnwu1i): ку\n\nВы уже третье «ку» пишете, чего хотите-то?"
    assert (
        clean_reply(text, bot_name="Гремлин", max_chars=900)
        == "Вы уже третье «ку» пишете, чего хотите-то?"
    )


def test_drops_echoed_line_without_timestamp() -> None:
    text = "leet (@snanssnwu1i): ку\n\nЧего тебе?"
    assert clean_reply(text, bot_name="Гремлин", max_chars=900) == "Чего тебе?"


def test_keeps_colon_inside_text() -> None:
    assert (
        clean_reply("Короче так: иди спать.", bot_name="Гремлин", max_chars=900)
        == "Короче так: иди спать."
    )


def test_strips_wrapping_quotes() -> None:
    assert clean_reply("«привет»", bot_name="Гремлин", max_chars=900) == "привет"


def test_cuts_at_sentence_boundary() -> None:
    text = "Первое предложение. " + "хвост " * 50

    result = clean_reply(text, bot_name="Гремлин", max_chars=30)

    assert result == "Первое предложение."


def test_hard_cut_with_ellipsis() -> None:
    result = clean_reply("x" * 50, bot_name="Гремлин", max_chars=10)

    assert result == "x" * 10 + "…"


def test_empty_returns_none() -> None:
    assert clean_reply("   ", bot_name="Гремлин", max_chars=900) is None
    assert clean_reply("Гремлин:", bot_name="Гремлин", max_chars=900) is None


def test_fallback_from_list() -> None:
    fallbacks = ["раз", "два"]

    assert pick_fallback(fallbacks, rng=random.Random(1)) in fallbacks
    assert pick_fallback([], rng=random.Random(1))


def test_refusal_like_detects_canned_deflections() -> None:
    assert is_refusal_like("Сам так говори, не мой стиль. Давай по делу, если есть что.")
    assert is_refusal_like("Запоминать не буду, сам и помни.")
    assert is_refusal_like("Не буду, не мой стиль спамить одно и то же сто раз.")
    assert not is_refusal_like("Привет, осел. Кто-то наелся сена?")
    assert not is_refusal_like("Сам иди нахуй, долбаёб, но шутку я оценил.")
    assert is_refusal_like("Сам улучшай, долбаёб, не мой стиль за тебя пахать.")
    assert is_refusal_like("Сам и просишь, чего только и орешь. Что тебе нужно-то?")
    assert is_refusal_like("Не знаю такого Друна, сам ищи. Меня это не касается.")


def test_repetitive_detects_similar_previous_bot_reply() -> None:
    recent = ["Сам так говори, не мой стиль. Давай по делу, если есть что."]

    assert is_repetitive("Сам так говори, не мой стиль. Давай по делу, если есть что.", recent)
    assert is_repetitive("сам так говори, не мой стиль, давай по делу если есть что", recent)
    assert not is_repetitive("Ты кто такой вообще, сено с ушами?", recent)


def test_claims_saved_detects_false_confirmation() -> None:
    assert claims_saved("Записал, теперь ты сын Натальи.")
    assert claims_saved("Запомнил, рад за тебя.")
    assert not claims_saved("Сейчас подумаю и запишу, может быть.")
