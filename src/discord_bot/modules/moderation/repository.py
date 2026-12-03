"""Persistence for moderation settings and warnings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from discord_bot.database import Database


@dataclass(frozen=True, slots=True)
class Warning:
    id: int
    guild_id: int
    user_id: int
    moderator_id: int
    reason: str
    created_at: datetime


class ModerationRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def get_log_channel(self, guild_id: int) -> int | None:
        row = await self.db.fetchone(
            "SELECT log_channel_id FROM moderation_config WHERE guild_id = ?", (guild_id,)
        )
        if row is None or row["log_channel_id"] is None:
            return None
        return int(row["log_channel_id"])

    async def set_log_channel(self, guild_id: int, channel_id: int | None) -> None:
        await self.db.execute(
            """
            INSERT INTO moderation_config (guild_id, log_channel_id) VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET log_channel_id = excluded.log_channel_id
            """,
            (guild_id, channel_id),
        )

    async def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str) -> int:
        cursor = await self.db.execute(
            """
            INSERT INTO moderation_warnings (guild_id, user_id, moderator_id, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (guild_id, user_id, moderator_id, reason, datetime.now(UTC).isoformat()),
        )
        return int(cursor.lastrowid or 0)

    async def list_warnings(self, guild_id: int, user_id: int, *, limit: int = 10) -> list[Warning]:
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, user_id, moderator_id, reason, created_at
            FROM moderation_warnings
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [
            Warning(
                id=row["id"],
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                moderator_id=row["moderator_id"],
                reason=row["reason"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    async def count_warnings(self, guild_id: int, user_id: int) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM moderation_warnings WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return int(value or 0)

    async def clear_warnings(self, guild_id: int, user_id: int) -> int:
        cursor = await self.db.execute(
            "DELETE FROM moderation_warnings WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return cursor.rowcount
