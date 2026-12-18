"""Пост-обработка ответа модели и fallback-фразы."""

from __future__ import annotations

import random
import re
from collections.abc import Sequence

_MIN_CUT_RATIO = 0.6

_TIMESTAMP_RE = re.compile(r"^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]\s*")
_ECHO_LINE_RE = re.compile(r"^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]\s+[^:\n]{1,80}:\s*")
_USER_LABEL_RE = re.compile(r"^\s*[^:\n]{1,80}\(@\w+\)\s*:\s*")


def _strip_transcript_echoes(text: str) -> str:
    """Убрать скопированные из промпта строки переписки перед ответом.

    Модель иногда начинает ответ строкой вида
    `[23:00] leet (@user): ку`, а уже потом пишет саму реплику.
    """
    lines = text.strip().splitlines()
    while len(lines) > 1:
        first = lines[0].strip()
        if not first:
            lines.pop(0)
            continue
        if _ECHO_LINE_RE.match(first) or _USER_LABEL_RE.match(first):
            lines.pop(0)
            continue
        break
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(lines).strip()


def _strip_leading_labels(text: str, bot_name: str) -> str:
    """Убрать метку времени и подпись автора в начале ответа."""
    bot_prefix_re = re.compile(
        rf"^(?:{re.escape(bot_name)}|гремлин|бот|ассистент|assistant)\s*[:：\-—]\s*",
        re.IGNORECASE,
    )
    cleaned = text.strip()
    while True:
        before = cleaned
        if _TIMESTAMP_RE.match(cleaned):
            cleaned = _TIMESTAMP_RE.sub("", cleaned, count=1)
            cleaned = _USER_LABEL_RE.sub("", cleaned, count=1)
            cleaned = bot_prefix_re.sub("", cleaned, count=1).strip()
        elif _USER_LABEL_RE.match(cleaned):
            cleaned = _USER_LABEL_RE.sub("", cleaned, count=1).strip()
        elif bot_prefix_re.match(cleaned):
            cleaned = bot_prefix_re.sub("", cleaned, count=1).strip()
        if cleaned == before:
            break
    return cleaned


def clean_reply(text: str, *, bot_name: str, max_chars: int) -> str | None:
    """Убрать служебные префиксы, лишние кавычки и обрезать по границе фразы."""
    if not text:
        return None

    cleaned = _strip_transcript_echoes(text)
    cleaned = _strip_leading_labels(cleaned, bot_name)

    if len(cleaned) >= 2 and cleaned[0] in '«"“' and cleaned[-1] in '»"”':
        cleaned = cleaned[1:-1].strip()
        cleaned = _strip_leading_labels(cleaned, bot_name)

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
