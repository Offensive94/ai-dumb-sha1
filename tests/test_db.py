from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from gremlin.db import Database
from gremlin.repositories import Store


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[Store]:
    db = Database(tmp_path / "test.db")
    await db.connect()
    yield Store(db)
    await db.close()


async def _add(store: Store, message_id: int, text: str, user_id: int = 1, keep: int = 500) -> None:
    await store.add_message(
        chat_id=100,
        message_id=message_id,
        user_id=user_id,
        username=f"user{user_id}",
        display_name=f"User {user_id}",
        text=text,
        is_bot=False,
        keep=keep,
    )


async def test_messages_roundtrip_and_order(store: Store) -> None:
    for index in range(5):
        await _add(store, index, f"m{index}")

    messages = await store.get_recent_messages(100, limit=3)

    assert [m.text for m in messages] == ["m2", "m3", "m4"]
    assert messages[-1].display_name == "User 1"


async def test_messages_trimmed(store: Store) -> None:
    for index in range(6):
        await _add(store, index, f"m{index}", keep=3)

    messages = await store.get_recent_messages(100, limit=10)

    assert [m.text for m in messages] == ["m3", "m4", "m5"]


async def test_duplicate_message_ignored(store: Store) -> None:
    await _add(store, 1, "first")
    await _add(store, 1, "second")

    messages = await store.get_recent_messages(100, limit=10)

    assert len(messages) == 1
    assert messages[0].text == "first"


async def test_touch_keeps_bio(store: Store) -> None:
    await store.upsert_participant(
        chat_id=100,
        user_id=7,
        username="petya",
        display_name="Петя",
        bio="Сварщик",
    )

    await store.touch_participant(100, 7, "petya_new", "Пётр")

    participant = await store.get_participant(100, 7)
    assert participant is not None
    assert participant.bio == "Сварщик"
    assert participant.username == "petya_new"
    assert participant.display_name == "Пётр"


async def test_set_bio(store: Store) -> None:
    await store.touch_participant(100, 7, "petya", "Петя")

    await store.set_bio(100, 7, "Боится собак")
    participant = await store.get_participant(100, 7)

    assert participant is not None
    assert participant.bio == "Боится собак"

    await store.set_bio(100, 7, None)
    participant = await store.get_participant(100, 7)
    assert participant is not None
    assert participant.bio is None


async def test_find_user_by_username(store: Store) -> None:
    await _add(store, 1, "привет", user_id=42)

    found = await store.find_user_by_username(100, "@user42")

    assert found is not None
    assert found[0] == 42


async def test_find_user_by_username_missing(store: Store) -> None:
    assert await store.find_user_by_username(100, "@nobody") is None


async def test_settings(store: Store) -> None:
    assert await store.get_setting(100, "reset_at") is None

    await store.set_setting(100, "reset_at", "2026-12-19 12:00:00")
    await store.set_setting(100, "reset_at", "2026-12-19 13:00:00")

    assert await store.get_setting(100, "reset_at") == "2026-12-19 13:00:00"


async def test_stats_and_usage(store: Store) -> None:
    await _add(store, 1, "привет")
    await store.log_usage(
        chat_id=100,
        model="test-model",
        prompt_tokens=10,
        completion_tokens=5,
        latency_ms=123,
    )

    stats = await store.stats(100)

    assert stats["messages"] == 1
    assert stats["replies"] == 1
    assert stats["prompt_tokens_day"] == 10
    assert stats["completion_tokens_day"] == 5
