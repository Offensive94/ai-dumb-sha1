"""Импорт участников из personas.yaml."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from gremlin.repositories import Store

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PersonaSeed:
    user_id: int
    username: str | None
    display_name: str
    bio: str | None = None
    style: str | None = None
    relationship: str | None = None


def load_personas(path: Path) -> list[PersonaSeed]:
    """Прочитать personas.yaml. Отсутствующий файл — это не ошибка."""
    if not path.exists():
        logger.info("personas file not found: %s", path)
        return []

    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: ожидался YAML-словарь")
    items = raw.get("participants", [])
    if not isinstance(items, list):
        raise ValueError(f"{path}: participants должен быть списком")

    seeds: list[PersonaSeed] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"{path}: участник должен быть словарём: {item!r}")
        try:
            user_id = int(item["user_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path}: плохой user_id у участника {item!r}") from exc
        username = _clean(item.get("username"))
        display_name = _clean(item.get("display_name")) or username or f"id{user_id}"
        seeds.append(
            PersonaSeed(
                user_id=user_id,
                username=username,
                display_name=display_name,
                bio=_clean(item.get("bio")),
                style=_clean(item.get("style")),
                relationship=_clean(item.get("relationship")),
            )
        )
    return seeds


async def import_personas(store: Store, chat_id: int, seeds: list[PersonaSeed]) -> int:
    """Добавить отсутствующих участников. Существующие био не перетираем."""
    imported = 0
    for seed in seeds:
        existing = await store.get_participant(chat_id, seed.user_id)
        if existing is None:
            await store.upsert_participant(
                chat_id=chat_id,
                user_id=seed.user_id,
                username=seed.username,
                display_name=seed.display_name,
                bio=seed.bio,
                style=seed.style,
                relationship=seed.relationship,
            )
            imported += 1
        else:
            await store.touch_participant(chat_id, seed.user_id, seed.username, seed.display_name)
    return imported


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
