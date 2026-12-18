"""Общее состояние приложения и перезагрузка конфига."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from gremlin.config import AppConfig, EnvSettings, load_config
from gremlin.llm import LLMClient
from gremlin.personas import import_personas, load_personas
from gremlin.repositories import Store
from gremlin.triggers import TriggerEngine

logger = logging.getLogger(__name__)


@dataclass
class AppContext:
    config: AppConfig
    env: EnvSettings
    store: Store
    llm: LLMClient
    triggers: TriggerEngine
    bot_id: int
    bot_username: str
    config_path: Path
    allowed_chat_id: int = 0
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    _reload_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def bootstrap(self) -> None:
        await self.ensure_allowed_chat()
        if self.allowed_chat_id:
            await self._import_personas(self.allowed_chat_id)
            await self._apply_chat_settings()

    async def ensure_allowed_chat(self) -> int:
        if self.allowed_chat_id == 0:
            raw = await self.store.get_setting(0, "allowed_chat_id")
            if raw:
                self.allowed_chat_id = int(raw)
                logger.info("allowed chat loaded from db: %s", self.allowed_chat_id)
        return self.allowed_chat_id

    async def bind_chat(self, chat_id: int) -> None:
        await self.store.set_setting(0, "allowed_chat_id", str(chat_id))
        self.allowed_chat_id = chat_id
        await self.store.set_setting(
            chat_id, "bound_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )
        await self._import_personas(chat_id)
        await self._apply_chat_settings()
        logger.info("chat bound: %s", chat_id)

    async def reload(self) -> None:
        async with self._reload_lock:
            config, env = load_config(self.config_path)
            self.config = config
            self.env = env

            await self.llm.close()
            self.llm = LLMClient(config.llm, env.nvidia_api_key)
            self.triggers.update_config(config.behavior)

            if self.allowed_chat_id:
                await self._import_personas(self.allowed_chat_id)
                await self._apply_chat_settings()
            logger.info("config reloaded: %s", self.config_path)

    async def chat_notes(self, chat_id: int) -> str:
        """Заметки о чате: значение из БД (если задано) или из config.yaml."""
        raw = await self.store.get_setting(chat_id, "chat_notes")
        if raw is not None:
            return raw
        return self.config.bot.chat_notes

    async def _import_personas(self, chat_id: int) -> None:
        path = self.config_path.parent / "personas.yaml"
        try:
            seeds = load_personas(path)
            imported = await import_personas(self.store, chat_id, seeds)
            logger.info("personas: %s new from %s", imported, path)
        except ValueError:
            logger.exception("personas import failed: %s", path)

    async def _apply_chat_settings(self) -> None:
        raw = await self.store.get_setting(self.allowed_chat_id, "random_reply_chance")
        if raw is None:
            return
        try:
            self.triggers.set_chance(self.allowed_chat_id, float(raw))
        except ValueError:
            logger.warning("bad random_reply_chance in settings: %r", raw)
