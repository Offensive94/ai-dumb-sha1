"""Точка входа: long polling."""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

from gremlin.app import AppContext
from gremlin.config import load_config
from gremlin.db import Database
from gremlin.handlers import admin as admin_handlers
from gremlin.handlers import chat as chat_handlers
from gremlin.llm import LLMClient
from gremlin.logging_setup import setup_logging
from gremlin.repositories import Store
from gremlin.triggers import TriggerEngine

logger = logging.getLogger(__name__)

COMMANDS = [
    BotCommand(command="help", description="Как со мной общаться"),
    BotCommand(command="bio", description="Био участника"),
    BotCommand(command="stats", description="Статистика чата"),
]


async def _optimize_loop(store: Store, hours: int) -> None:
    while True:
        await asyncio.sleep(hours * 3600)
        try:
            await store.optimize()
            logger.info("database optimized")
        except Exception:
            logger.exception("database optimize failed")


async def run() -> None:
    config, env = load_config()
    setup_logging(env.log_level or config.resources.log_level)

    if not env.bot_token:
        logger.error("BOT_TOKEN пуст. Заполни .env и перезапусти сервис.")
        raise SystemExit(2)
    if not env.nvidia_api_key:
        logger.error("NVIDIA_API_KEY пуст. Заполни .env и перезапусти сервис.")
        raise SystemExit(2)

    db = Database(Path("data/gremlin.db"))
    await db.connect()
    store = Store(db)

    bot = Bot(
        token=env.bot_token,
        default=DefaultBotProperties(parse_mode=None),
    )
    me = await bot.get_me()
    logger.info("starting as @%s (id=%s)", me.username, me.id)

    llm = LLMClient(config.llm, env.nvidia_api_key)
    app = AppContext(
        config=config,
        env=env,
        store=store,
        llm=llm,
        triggers=TriggerEngine(config.behavior),
        bot_id=me.id,
        bot_username=me.username or "",
        config_path=Path(env.config_path),
        allowed_chat_id=config.telegram.allowed_chat_id,
    )
    await app.bootstrap()
    logger.info(
        "allowed_chat_id=%s model=%s context=%s",
        app.allowed_chat_id or "unbound",
        config.llm.model,
        config.behavior.context_messages,
    )

    await bot.set_my_commands(COMMANDS)

    dp = Dispatcher(app=app)
    dp.include_router(admin_handlers.router)
    dp.include_router(chat_handlers.router)

    optimize_task = asyncio.create_task(
        _optimize_loop(store, config.resources.db_optimize_interval_hours)
    )

    try:
        await dp.start_polling(bot, allowed_updates=["message"])
    finally:
        optimize_task.cancel()
        await llm.close()
        await bot.session.close()
        await db.close()
        logger.info("stopped")


def main() -> int:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
