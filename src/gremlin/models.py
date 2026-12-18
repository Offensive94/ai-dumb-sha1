"""Модели предметной области."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Message:
    id: int
    chat_id: int
    message_id: int
    user_id: int | None
    username: str | None
    display_name: str
    text: str
    is_bot: bool
    created_at: str

    @property
    def clock(self) -> str:
        """HH:MM из строки вида 'YYYY-MM-DD HH:MM:SS'."""
        return self.created_at[11:16] if len(self.created_at) >= 16 else ""


@dataclass(slots=True)
class Participant:
    chat_id: int
    user_id: int
    username: str | None
    display_name: str
    bio: str | None = None
    style: str | None = None
    relationship: str | None = None

    @property
    def label(self) -> str:
        if self.username:
            return f"{self.display_name} (@{self.username})"
        return self.display_name
