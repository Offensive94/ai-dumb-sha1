"""Репозитории: единственное место, где живёт SQL."""

from __future__ import annotations

from collections.abc import Sequence

from gremlin.db import Database
from gremlin.models import Message, Participant
from gremlin.utils import local_now_str


class Store:
    def __init__(self, db: Database) -> None:
        self.db = db

    # --- messages ---------------------------------------------------------

    async def add_message(
        self,
        *,
        chat_id: int,
        message_id: int,
        user_id: int | None,
        username: str | None,
        display_name: str,
        text: str,
        is_bot: bool,
        keep: int = 500,
    ) -> None:
        conn = self.db.conn
        await conn.execute(
            """
            INSERT OR IGNORE INTO messages
                (chat_id, message_id, user_id, username, display_name, text, is_bot)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (chat_id, message_id, user_id, username, display_name, text[:4000], int(is_bot)),
        )
        await conn.execute(
            """
            DELETE FROM messages
            WHERE chat_id = ?
              AND id NOT IN (
                  SELECT id FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?
              )
            """,
            (chat_id, chat_id, keep),
        )
        await conn.commit()

    async def get_recent_messages(
        self, chat_id: int, limit: int, after: str | None = None
    ) -> list[Message]:
        conn = self.db.conn
        if after:
            cursor = await conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM messages
                    WHERE chat_id = ? AND created_at >= ?
                    ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (chat_id, after, limit),
            )
        else:
            cursor = await conn.execute(
                """
                SELECT * FROM (
                    SELECT * FROM messages
                    WHERE chat_id = ?
                    ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (chat_id, limit),
            )
        rows = await cursor.fetchall()
        return [
            Message(
                id=row["id"],
                chat_id=row["chat_id"],
                message_id=row["message_id"],
                user_id=row["user_id"],
                username=row["username"],
                display_name=row["display_name"],
                text=row["text"],
                is_bot=bool(row["is_bot"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # --- participants -----------------------------------------------------

    async def touch_participant(
        self,
        chat_id: int,
        user_id: int,
        username: str | None,
        display_name: str,
    ) -> None:
        """Завести участника или обновить имя, не трогая био."""
        conn = self.db.conn
        await conn.execute(
            """
            INSERT INTO participants (chat_id, user_id, username, display_name)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (chat_id, user_id) DO UPDATE SET
                username = COALESCE(excluded.username, participants.username),
                display_name = excluded.display_name
            """,
            (chat_id, user_id, username, display_name or f"id{user_id}"),
        )
        await conn.commit()

    async def upsert_participant(
        self,
        *,
        chat_id: int,
        user_id: int,
        username: str | None,
        display_name: str,
        bio: str | None = None,
        style: str | None = None,
        relationship: str | None = None,
    ) -> None:
        conn = self.db.conn
        await conn.execute(
            """
            INSERT INTO participants
                (chat_id, user_id, username, display_name, bio, style, relationship)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (chat_id, user_id) DO UPDATE SET
                username = COALESCE(excluded.username, participants.username),
                display_name = excluded.display_name,
                bio = COALESCE(excluded.bio, participants.bio),
                style = COALESCE(excluded.style, participants.style),
                relationship = COALESCE(excluded.relationship, participants.relationship),
                updated_at = datetime('now', 'localtime')
            """,
            (chat_id, user_id, username, display_name, bio, style, relationship),
        )
        await conn.commit()

    async def set_bio(self, chat_id: int, user_id: int, bio: str | None) -> None:
        conn = self.db.conn
        await conn.execute(
            """
            UPDATE participants
            SET bio = ?, updated_at = datetime('now', 'localtime')
            WHERE chat_id = ? AND user_id = ?
            """,
            (bio, chat_id, user_id),
        )
        await conn.commit()

    async def get_participant(self, chat_id: int, user_id: int) -> Participant | None:
        cursor = await self.db.conn.execute(
            "SELECT * FROM participants WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        )
        row = await cursor.fetchone()
        return _row_to_participant(row) if row else None

    async def get_participants(
        self, chat_id: int, user_ids: Sequence[int]
    ) -> dict[int, Participant]:
        unique = list(dict.fromkeys(user_ids))[:50]
        if not unique:
            return {}
        placeholders = ", ".join("?" for _ in unique)
        cursor = await self.db.conn.execute(
            f"SELECT * FROM participants WHERE chat_id = ? AND user_id IN ({placeholders})",
            (chat_id, *unique),
        )
        rows = await cursor.fetchall()
        return {row["user_id"]: _row_to_participant(row) for row in rows}

    async def list_participants(self, chat_id: int, limit: int = 100) -> list[Participant]:
        cursor = await self.db.conn.execute(
            """
            SELECT * FROM participants
            WHERE chat_id = ?
            ORDER BY display_name COLLATE NOCASE ASC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        rows = await cursor.fetchall()
        return [_row_to_participant(row) for row in rows]

    async def find_user_by_username(
        self, chat_id: int, username: str
    ) -> tuple[int, str | None, str] | None:
        """Найти user_id по @username: сначала в participants, потом в messages."""
        clean = username.lstrip("@")
        conn = self.db.conn
        cursor = await conn.execute(
            """
            SELECT user_id, username, display_name FROM participants
            WHERE chat_id = ? AND lower(username) = lower(?)
            LIMIT 1
            """,
            (chat_id, clean),
        )
        row = await cursor.fetchone()
        if row:
            return int(row["user_id"]), row["username"], row["display_name"]

        cursor = await conn.execute(
            """
            SELECT user_id, username, display_name FROM messages
            WHERE chat_id = ? AND lower(username) = lower(?)
            ORDER BY id DESC LIMIT 1
            """,
            (chat_id, clean),
        )
        row = await cursor.fetchone()
        if row:
            return int(row["user_id"]), row["username"], row["display_name"]
        return None

    # --- settings ---------------------------------------------------------

    async def get_setting(self, chat_id: int, key: str) -> str | None:
        cursor = await self.db.conn.execute(
            "SELECT value FROM settings WHERE chat_id = ? AND key = ?",
            (chat_id, key),
        )
        row = await cursor.fetchone()
        return row["value"] if row else None

    async def set_setting(self, chat_id: int, key: str, value: str) -> None:
        conn = self.db.conn
        await conn.execute(
            """
            INSERT INTO settings (chat_id, key, value) VALUES (?, ?, ?)
            ON CONFLICT (chat_id, key) DO UPDATE SET value = excluded.value
            """,
            (chat_id, key, value),
        )
        await conn.commit()

    async def delete_setting(self, chat_id: int, key: str) -> None:
        conn = self.db.conn
        await conn.execute(
            "DELETE FROM settings WHERE chat_id = ? AND key = ?",
            (chat_id, key),
        )
        await conn.commit()

    # --- usage / stats ----------------------------------------------------

    async def log_usage(
        self,
        *,
        chat_id: int,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
    ) -> None:
        conn = self.db.conn
        await conn.execute(
            """
            INSERT INTO usage (chat_id, model, prompt_tokens, completion_tokens, latency_ms)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, model, prompt_tokens, completion_tokens, latency_ms),
        )
        await conn.commit()

    async def stats(self, chat_id: int) -> dict[str, int]:
        conn = self.db.conn
        cursor = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM messages WHERE chat_id = ?) AS messages,
                (SELECT COUNT(*) FROM messages WHERE chat_id = ? AND is_bot = 1) AS bot_messages,
                (SELECT COUNT(*) FROM participants WHERE chat_id = ?) AS participants,
                (SELECT COUNT(*) FROM usage WHERE chat_id = ?) AS replies,
                (SELECT COALESCE(SUM(prompt_tokens), 0) FROM usage
                    WHERE chat_id = ? AND created_at >= datetime('now', 'localtime', '-1 day')
                ) AS prompt_tokens_day,
                (SELECT COALESCE(SUM(completion_tokens), 0) FROM usage
                    WHERE chat_id = ? AND created_at >= datetime('now', 'localtime', '-1 day')
                ) AS completion_tokens_day
            """,
            (chat_id,) * 6,
        )
        row = await cursor.fetchone()
        return {key: int(row[key]) for key in row.keys()} if row else {}

    async def optimize(self) -> None:
        await self.db.conn.execute("PRAGMA optimize")
        await self.db.conn.commit()

    # --- helpers ----------------------------------------------------------

    async def reset_context(self, chat_id: int) -> None:
        await self.set_setting(chat_id, "reset_at", local_now_str())


def _row_to_participant(row) -> Participant:  # type: ignore[no-untyped-def]
    return Participant(
        chat_id=row["chat_id"],
        user_id=row["user_id"],
        username=row["username"],
        display_name=row["display_name"],
        bio=row["bio"],
        style=row["style"],
        relationship=row["relationship"],
    )
