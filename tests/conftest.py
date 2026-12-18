from __future__ import annotations

from datetime import datetime, timezone

import pytest

from gremlin.config import AppConfig, BehaviorConfig, BotConfig


@pytest.fixture
def config() -> AppConfig:
    return AppConfig(
        bot=BotConfig(
            name="Гремлин",
            persona="Ты саркастичный гремлин.",
            rules=["Отвечай коротко.", "Не выдумывай факты."],
        ),
        behavior=BehaviorConfig(random_reply_chance=0.0),
    )


@pytest.fixture
def now() -> datetime:
    return datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
