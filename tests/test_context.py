from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from gremlin.config import BehaviorConfig
from gremlin.context import build_context
from gremlin.db import Database
from gremlin.repositories import Store


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[Store]:
    db = Database(tmp_path / "context.db")
    await db.connect()
    yield Store(db)
    await db.close()


async def test_truncates_long_messages(store: Store) -> None:
    await store.add_message(
        chat_id=1,
        message_id=1,
        user_id=1,
        username="vasya",
        display_name="Вася",
        text="x" * 100,
        is_bot=False,
    )

    window = await build_context(store, 1, BehaviorConfig(context_message_chars=50))

    assert len(window.messages) == 1
    assert window.messages[0].text == "x" * 49 + "…"


async def test_drops_old_messages_to_fit_budget(store: Store) -> None:
    for index in range(30):
        await store.add_message(
            chat_id=1,
            message_id=index,
            user_id=1,
            username="vasya",
            display_name="Вася",
            text="y" * 100,
            is_bot=False,
        )

    window = await build_context(
        store,
        1,
        BehaviorConfig(
            context_messages=100,
            context_message_chars=50,
            history_token_budget=500,
        ),
    )

    assert len(window.messages) == 10
    assert window.dropped == 20
    assert window.messages[-1].message_id == 29


async def test_collects_participants(store: Store) -> None:
    for index, user_id in enumerate([1, 2, 1]):
        await store.add_message(
            chat_id=1,
            message_id=index,
            user_id=user_id,
            username=f"user{user_id}",
            display_name=f"User {user_id}",
            text="привет",
            is_bot=False,
        )
        await store.touch_participant(1, user_id, f"user{user_id}", f"User {user_id}")

    window = await build_context(store, 1, BehaviorConfig())

    assert set(window.participants) == {1, 2}


async def test_respects_after_filter(store: Store) -> None:
    await store.add_message(
        chat_id=1,
        message_id=1,
        user_id=1,
        username="vasya",
        display_name="Вася",
        text="старое",
        is_bot=False,
    )
    await store.set_setting(1, "reset_at", "2999-01-01 00:00:00")

    window = await build_context(
        store, 1, BehaviorConfig(), after=await store.get_setting(1, "reset_at")
    )

    assert window.messages == []
