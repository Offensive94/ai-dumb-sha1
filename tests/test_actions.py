from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from gremlin.actions import run_tool
from gremlin.config import AppConfig, BotConfig
from gremlin.db import Database
from gremlin.repositories import Store


async def _make_app(tmp_path: Path, *, notes: str = "") -> SimpleNamespace:
    db = Database(tmp_path / "actions.db")
    await db.connect()
    store = Store(db)
    config = AppConfig(bot=BotConfig(chat_notes=notes))
    return SimpleNamespace(store=store, config=config, db=db)


async def test_update_participant_by_username(tmp_path: Path) -> None:
    app = await _make_app(tmp_path)
    await app.store.touch_participant(100, 42, "petya", "Петя")
    try:
        result = await run_tool(
            app,
            100,
            1,
            "update_participant",
            '{"target": "@petya", "bio": "сварщик, боится собак", "style": "дерзкий"}',
        )
        participant = await app.store.get_participant(100, 42)
    finally:
        await app.db.close()

    assert result.startswith("OK:")
    assert participant is not None
    assert participant.bio == "сварщик, боится собак"
    assert participant.style == "дерзкий"


async def test_update_participant_by_name_and_self(tmp_path: Path) -> None:
    app = await _make_app(tmp_path)
    await app.store.touch_participant(100, 42, "petya", "Петя")
    await app.store.touch_participant(100, 7, "vasya", "Вася")
    try:
        await run_tool(
            app, 100, 7, "update_participant", {"target": "Петя", "relationship": "дружбан"}
        )
        await run_tool(app, 100, 7, "update_participant", {"target": "я", "bio": "люблю пиво"})
        petya = await app.store.get_participant(100, 42)
        vasya = await app.store.get_participant(100, 7)
    finally:
        await app.db.close()

    assert petya is not None and petya.relationship == "дружбан"
    assert vasya is not None and vasya.bio == "люблю пиво"


async def test_update_participant_creates_unknown_numeric_id(tmp_path: Path) -> None:
    app = await _make_app(tmp_path)
    try:
        result = await run_tool(
            app, 100, 1, "update_participant", {"target": "123456789", "bio": "новый человек"}
        )
        participant = await app.store.get_participant(100, 123456789)
    finally:
        await app.db.close()

    assert result.startswith("OK:")
    assert participant is not None
    assert participant.display_name == "id123456789"
    assert participant.bio == "новый человек"


async def test_remember_fact_updates_self_bio_and_unknown_goes_to_notes(
    tmp_path: Path,
) -> None:
    app = await _make_app(tmp_path)
    await app.store.touch_participant(100, 7, "vasya", "Вася")
    try:
        own = await run_tool(app, 100, 7, "remember_fact", {"subject": "я", "fact": "срал в кадык"})
        other = await run_tool(
            app, 100, 7, "remember_fact", {"subject": "Рамазан", "fact": "Рамазан сын Натальи"}
        )
        vasya = await app.store.get_participant(100, 7)
        notes = await app.store.get_setting(100, "chat_notes")
    finally:
        await app.db.close()

    assert own.startswith("OK:")
    assert vasya is not None and vasya.bio == "срал в кадык"
    assert other.startswith("OK:")
    assert notes == "Рамазан сын Натальи"


async def test_update_participant_reports_ambiguity_and_saves_unknown_to_notes(
    tmp_path: Path,
) -> None:
    app = await _make_app(tmp_path)
    await app.store.touch_participant(100, 1, "petya1", "Петя Первый")
    await app.store.touch_participant(100, 2, "petya2", "Петя Второй")
    try:
        unknown = await run_tool(
            app, 100, 1, "update_participant", {"target": "Таир", "bio": "сын бляди"}
        )
        ambiguous = await run_tool(
            app, 100, 1, "update_participant", {"target": "Петя", "bio": "x"}
        )
        empty = await run_tool(app, 100, 1, "update_participant", {"target": "@petya1"})
        notes = await app.store.get_setting(100, "chat_notes")
    finally:
        await app.db.close()

    assert unknown.startswith("OK:")
    assert "заметках" in unknown
    assert notes == "Таир: сын бляди"
    assert ambiguous.startswith("ERROR:")
    assert "неоднозначный" in ambiguous
    assert empty.startswith("ERROR:")


async def test_add_chat_note_uses_config_then_db(tmp_path: Path) -> None:
    app = await _make_app(tmp_path, notes="старый мем")
    try:
        result = await run_tool(app, 100, 1, "add_chat_note", {"note": "новый мем про лопату"})
        saved = await app.store.get_setting(100, "chat_notes")
    finally:
        await app.db.close()

    assert result.startswith("OK:")
    assert saved == "старый мем\nновый мем про лопату"


async def test_cleared_db_value_falls_back_to_config(tmp_path: Path) -> None:
    app = await _make_app(tmp_path, notes="из конфига")
    try:
        await run_tool(app, 100, 1, "set_chat_notes", {"text": ""})
        saved = await app.store.get_setting(100, "chat_notes")
        await run_tool(app, 100, 1, "add_chat_note", {"note": "к конфигу"})
        updated = await app.store.get_setting(100, "chat_notes")
    finally:
        await app.db.close()

    assert saved is None
    assert updated == "из конфига\nк конфигу"


async def test_set_and_clear_chat_notes(tmp_path: Path) -> None:
    app = await _make_app(tmp_path)
    try:
        await run_tool(app, 100, 1, "set_chat_notes", {"text": "раз\nдва"})
        replaced = await app.store.get_setting(100, "chat_notes")
        await run_tool(app, 100, 1, "set_chat_notes", {"text": ""})
        cleared = await app.store.get_setting(100, "chat_notes")
    finally:
        await app.db.close()

    assert replaced == "раз\nдва"
    assert cleared is None
