"""Мелкие утилиты времени."""

from __future__ import annotations

from datetime import datetime


def local_now() -> datetime:
    return datetime.now()


def local_now_str() -> str:
    return local_now().strftime("%Y-%m-%d %H:%M:%S")


def format_duration(seconds: float) -> str:
    total = int(seconds)
    days, rest = divmod(total, 86_400)
    hours, rest = divmod(rest, 3_600)
    minutes = rest // 60
    if days:
        return f"{days}д {hours}ч"
    if hours:
        return f"{hours}ч {minutes}м"
    return f"{minutes}м"
