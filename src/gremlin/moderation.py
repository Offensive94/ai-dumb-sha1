"""Пост-обработка ответа модели и fallback-фразы."""

from __future__ import annotations

import random
import re
from collections.abc import Sequence

_MIN_CUT_RATIO = 0.6


def clean_reply(text: str, *, bot_name: str, max_chars: int) -> str | None:
    """Убрать служебные префиксы, лишние кавычки и обрезать по границе фразы."""
    if not text:
        return None

    cleaned = text.strip()
    prefix_re = re.compile(
        rf"^\s*(?:{re.escape(bot_name)}|гремлин|бот|ассистент|assistant)\s*[:：\-—]\s*",
        re.IGNORECASE,
    )
    cleaned = prefix_re.sub("", cleaned).strip()

    if len(cleaned) >= 2 and cleaned[0] in '«"“' and cleaned[-1] in '»"”':
        cleaned = cleaned[1:-1].strip()

    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if not cleaned:
        return None

    if len(cleaned) > max_chars:
        head = cleaned[:max_chars]
        cut_at = max(head.rfind(". "), head.rfind("! "), head.rfind("? "), head.rfind("… "))
        if cut_at >= int(max_chars * _MIN_CUT_RATIO):
            cleaned = head[: cut_at + 1].strip()
        else:
            cleaned = head.rstrip() + "…"

    return cleaned or None


def pick_fallback(fallbacks: Sequence[str], rng: random.Random | None = None) -> str:
    if not fallbacks:
        return "Мозг гремлина ушёл покурить. Повтори."
    return (rng or random).choice(list(fallbacks))
