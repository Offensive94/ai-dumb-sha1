"""Пост-обработка ответа модели и fallback-фразы."""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from difflib import SequenceMatcher

_MIN_CUT_RATIO = 0.6

_REFUSAL_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bне\s+мой\s+стиль\b",
        r"\bдавай(?:те)?\s+по\s+делу\b",
        r"\b(?:что|чего)\s+тебе\s+нужно-то\b",
        r"\bчего\s+только\s+и\s+ор[её]шь\b",
        r"\bсам(?:а)?\s+и\s+(?:соси|помни|ищи|разбирайся|просишь)\b",
        r"\bсам(?:а)?\s+(?:улучшай|решай|думай|ищи|разбирайся)\b",
        r"\bменя\s+это\s+не\s+касается\b",
        r"\bзапоминать\s+не\s+буду\b",
        r"\bне\s+буду\b.{0,40}\b(?:помнить|запоминать|лезть|делать|писать|повторять|спамить)\b",
        r"\bне\s+собираюсь\b.{0,30}\b(?:помнить|запоминать|делать|писать|повторять)\b",
        r"\bмне\s+это\s+не\s+(?:нужно|касается|интересно)\b",
        r"\bне\s+моя\s+обязанность\b",
    )
)

_SAVED_CLAIM_RE = re.compile(
    r"\b(?:записал|записала|запомнил|запомнила|сохранил|сохранила|"
    r"добавил|добавила|обновил|обновила|вн[её]с|внесла|уже\s+записано)\b",
    re.IGNORECASE,
)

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


def is_refusal_like(text: str) -> bool:
    """Шаблонный отказ/отговорка, которые модель иногда выдаёт вместо ответа."""
    return any(pattern.search(text) for pattern in _REFUSAL_PATTERNS)


def claims_saved(text: str) -> bool:
    """Модель утверждает, что что-то запомнила/записала."""
    return bool(_SAVED_CLAIM_RE.search(text))


def normalize_reply(text: str) -> str:
    lowered = text.casefold().replace("ё", "е")
    return re.sub(r"\W+", " ", lowered).strip()


def is_repetitive(text: str, recent_bot_texts: Sequence[str], threshold: float = 0.88) -> bool:
    """Похоже ли на одну из последних реплик бота (шаблонный повтор)."""
    normalized = normalize_reply(text)
    if not normalized:
        return False
    for previous in recent_bot_texts:
        prior = normalize_reply(previous)
        if not prior:
            continue
        if normalized == prior:
            return True
        if SequenceMatcher(None, normalized, prior).ratio() >= threshold:
            return True
    return False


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
