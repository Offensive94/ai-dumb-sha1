"""Решение, отвечать ли на сообщение."""

from __future__ import annotations

import random
import re
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass

from gremlin.config import BehaviorConfig

RATE_WINDOW_SECONDS = 600


@dataclass(frozen=True, slots=True)
class Decision:
    reply: bool
    reason: str


class TriggerEngine:
    def __init__(self, config: BehaviorConfig, rng: random.Random | None = None) -> None:
        self.config = config
        self.rng = rng or random.Random()
        self._last_reply: dict[int, float] = {}
        self._reply_times: dict[int, deque[float]] = defaultdict(deque)
        self._chance_override: dict[int, float] = {}

    def update_config(self, config: BehaviorConfig) -> None:
        self.config = config

    def set_chance(self, chat_id: int, chance: float) -> None:
        self._chance_override[chat_id] = min(max(chance, 0.0), 1.0)

    def chance_for(self, chat_id: int) -> float:
        return self._chance_override.get(chat_id, self.config.random_reply_chance)

    def decide(
        self,
        *,
        chat_id: int,
        text: str,
        mentioned: bool,
        reply_to_bot: bool,
        is_command: bool,
        now: float,
        addressed: bool = False,
    ) -> Decision:
        if is_command:
            return Decision(False, "command")
        if mentioned:
            return Decision(True, "mention")
        if addressed:
            return Decision(True, "address")
        if reply_to_bot:
            return Decision(True, "reply")
        if len(text.strip()) < 3:
            return Decision(False, "too_short")

        chance = self.chance_for(chat_id)
        if chance <= 0:
            return Decision(False, "random_off")
        if not self._cooldown_ok(chat_id, now):
            return Decision(False, "cooldown")
        if not self._rate_ok(chat_id, now):
            return Decision(False, "rate_limit")
        if self.rng.random() < chance:
            return Decision(True, "random")
        return Decision(False, "random_miss")

    def register_reply(self, chat_id: int, now: float) -> None:
        self._last_reply[chat_id] = now
        times = self._reply_times[chat_id]
        times.append(now)
        cutoff = now - RATE_WINDOW_SECONDS
        while times and times[0] < cutoff:
            times.popleft()

    def reset(self, chat_id: int) -> None:
        self._last_reply.pop(chat_id, None)
        self._reply_times.pop(chat_id, None)

    def _cooldown_ok(self, chat_id: int, now: float) -> bool:
        last = self._last_reply.get(chat_id)
        return last is None or now - last >= self.config.cooldown_seconds

    def _rate_ok(self, chat_id: int, now: float) -> bool:
        times = self._reply_times[chat_id]
        cutoff = now - RATE_WINDOW_SECONDS
        while times and times[0] < cutoff:
            times.popleft()
        return len(times) < self.config.max_replies_per_10min


def is_mentioned(text: str, bot_username: str | None) -> bool:
    if not bot_username:
        return False
    return f"@{bot_username.lower()}" in text.lower()


def is_addressed(text: str, triggers: Sequence[str]) -> bool:
    """Обращение по имени/кличке без @ и реплая: «осёл», «гремлин» и формы."""
    lowered = text.casefold()
    for raw in triggers:
        trigger = raw.strip().casefold()
        if not trigger:
            continue
        pattern = rf"(?<![0-9a-zа-яё]){re.escape(trigger)}(?![0-9a-zа-яё])"
        if re.search(pattern, lowered):
            return True
    return False
