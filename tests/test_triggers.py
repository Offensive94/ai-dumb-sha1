from __future__ import annotations

import random

from gremlin.config import BehaviorConfig
from gremlin.triggers import TriggerEngine, is_addressed, is_mentioned


def _engine(**overrides) -> TriggerEngine:
    defaults = {
        "random_reply_chance": 0.0,
        "cooldown_seconds": 20,
        "max_replies_per_10min": 6,
    }
    defaults.update(overrides)
    return TriggerEngine(BehaviorConfig(**defaults), rng=random.Random(0))


def _decide(engine: TriggerEngine, *, now: float = 100.0, **overrides):
    params = {
        "chat_id": 1,
        "text": "привет",
        "mentioned": False,
        "reply_to_bot": False,
        "is_command": False,
        "now": now,
    }
    params.update(overrides)
    return engine.decide(**params)


def test_mention_always_replies() -> None:
    decision = _decide(_engine(), mentioned=True)
    assert decision.reply
    assert decision.reason == "mention"


def test_reply_to_bot_always_replies() -> None:
    decision = _decide(_engine(), reply_to_bot=True)
    assert decision.reply
    assert decision.reason == "reply"


def test_command_ignored() -> None:
    assert not _decide(_engine(), is_command=True, mentioned=True).reply


def test_short_message_ignored() -> None:
    assert not _decide(_engine(random_reply_chance=1.0), text="ok").reply


def test_random_off() -> None:
    assert not _decide(_engine()).reply


def test_random_always_with_chance_one() -> None:
    decision = _decide(_engine(random_reply_chance=1.0))
    assert decision.reply
    assert decision.reason == "random"


def test_cooldown_blocks_random() -> None:
    engine = _engine(random_reply_chance=1.0, cooldown_seconds=20)
    engine.register_reply(1, now=100.0)

    decision = _decide(engine, now=110.0)

    assert not decision.reply
    assert decision.reason == "cooldown"


def test_cooldown_expires() -> None:
    engine = _engine(random_reply_chance=1.0, cooldown_seconds=20)
    engine.register_reply(1, now=100.0)

    assert _decide(engine, now=121.0).reply


def test_cooldown_does_not_block_mention() -> None:
    engine = _engine(random_reply_chance=1.0, cooldown_seconds=20)
    engine.register_reply(1, now=100.0)

    assert _decide(engine, now=105.0, mentioned=True).reply


def test_rate_limit_blocks_random() -> None:
    engine = _engine(random_reply_chance=1.0, cooldown_seconds=0, max_replies_per_10min=2)
    engine.register_reply(1, now=100.0)
    engine.register_reply(1, now=101.0)

    decision = _decide(engine, now=102.0)

    assert not decision.reply
    assert decision.reason == "rate_limit"


def test_rate_window_slides() -> None:
    engine = _engine(random_reply_chance=1.0, cooldown_seconds=0, max_replies_per_10min=2)
    engine.register_reply(1, now=100.0)
    engine.register_reply(1, now=101.0)

    assert _decide(engine, now=701.0).reply


def test_chance_override() -> None:
    engine = _engine(random_reply_chance=0.0)
    engine.set_chance(1, 1.0)

    assert _decide(engine).reply
    assert engine.chance_for(1) == 1.0


def test_mention_detection() -> None:
    assert is_mentioned("эй @Gremlin_Bot, ты тут?", "gremlin_bot")
    assert not is_mentioned("просто текст", "gremlin_bot")
    assert not is_mentioned("@gremlin_bot", None)


def test_address_detection_word_boundaries() -> None:
    triggers = ["осел", "осёл", "гремлин"]

    assert is_addressed("Осёл, запиши в био Пети...", triggers)
    assert is_addressed("эй гремлин, ты где?", triggers)
    assert is_addressed("осел, ну ты понял", triggers)
    assert not is_addressed("оселом не назовут", triggers)
    assert not is_addressed("гремлинов много", triggers)
    assert not is_addressed("просто текст", triggers)


def test_address_always_replies_without_cooldown() -> None:
    engine = _engine(random_reply_chance=0.0, cooldown_seconds=999)
    engine.register_reply(1, now=100.0)

    decision = _decide(engine, now=101.0, addressed=True)

    assert decision.reply
    assert decision.reason == "address"
