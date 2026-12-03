"""Persistence for per-server welcome settings."""

from __future__ import annotations

from dataclasses import dataclass

from discord_bot.database import Database


@dataclass(frozen=True, slots=True)
class WelcomeConfig:
    channel_id: int
    message: str
    enabled: bool


class WelcomeRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def get(self, guild_id: int) -> WelcomeConfig | None:
        row = await self.db.fetchone(
            "SELECT channel_id, message, enabled FROM welcome_config WHERE guild_id = ?",
            (guild_id,),
        )
        if row is None:
            return None
        return WelcomeConfig(
            channel_id=int(row["channel_id"]),
            message=row["message"],
            enabled=bool(row["enabled"]),
        )

    async def set(self, guild_id: int, channel_id: int, message: str) -> None:
        await self.db.execute(
            """
            INSERT INTO welcome_config (guild_id, channel_id, message, enabled)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(guild_id) DO UPDATE SET
                channel_id = excluded.channel_id,
                message = excluded.message,
                enabled = 1
            """,
            (guild_id, channel_id, message),
        )

    async def disable(self, guild_id: int) -> bool:
        cursor = await self.db.execute(
            "UPDATE welcome_config SET enabled = 0 WHERE guild_id = ? AND enabled = 1",
            (guild_id,),
        )
        return cursor.rowcount > 0
