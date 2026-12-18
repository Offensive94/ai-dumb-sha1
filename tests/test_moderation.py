from __future__ import annotations

import random

from gremlin.moderation import clean_reply, pick_fallback


def test_strips_bot_prefix() -> None:
    assert clean_reply("Гремлин: привет", bot_name="Гремлин", max_chars=900) == "привет"
    assert clean_reply("Бот — ну ты понял", bot_name="Гремлин", max_chars=900) == "ну ты понял"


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
