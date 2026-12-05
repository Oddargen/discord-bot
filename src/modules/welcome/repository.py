"""Persistence for per-server welcome, leave and boost settings."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class WelcomeConfig:
    channel_id: int
    message: str
    enabled: bool
    template: str


class WelcomeRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def get(self, guild_id: int) -> WelcomeConfig | None:
        return await self._get("welcome_config", guild_id)

    async def set(
        self, guild_id: int, channel_id: int, message: str, template: str = "aurora"
    ) -> None:
        await self._set("welcome_config", guild_id, channel_id, message, template)

    async def disable(self, guild_id: int) -> bool:
        return await self._disable("welcome_config", guild_id)

    async def get_leave(self, guild_id: int) -> WelcomeConfig | None:
        return await self._get("welcome_leave_config", guild_id)

    async def set_leave(
        self, guild_id: int, channel_id: int, message: str, template: str = "aurora"
    ) -> None:
        await self._set("welcome_leave_config", guild_id, channel_id, message, template)

    async def disable_leave(self, guild_id: int) -> bool:
        return await self._disable("welcome_leave_config", guild_id)

    async def get_boost(self, guild_id: int) -> WelcomeConfig | None:
        return await self._get("welcome_boost_config", guild_id)

    async def set_boost(
        self, guild_id: int, channel_id: int, message: str, template: str = "aurora"
    ) -> None:
        await self._set("welcome_boost_config", guild_id, channel_id, message, template)

    async def disable_boost(self, guild_id: int) -> bool:
        return await self._disable("welcome_boost_config", guild_id)

    async def _get(self, table: str, guild_id: int) -> WelcomeConfig | None:
        row = await self.db.fetchone(
            f"SELECT channel_id, message, enabled, card_template FROM {table} WHERE guild_id = ?",
            (guild_id,),
        )
        if row is None:
            return None
        return WelcomeConfig(
            channel_id=int(row["channel_id"]),
            message=row["message"],
            enabled=bool(row["enabled"]),
            template=str(row["card_template"]),
        )

    async def _set(
        self, table: str, guild_id: int, channel_id: int, message: str, template: str
    ) -> None:
        await self.db.execute(
            f"""
            INSERT INTO {table} (guild_id, channel_id, message, enabled, card_template)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(guild_id) DO UPDATE SET
                channel_id = excluded.channel_id,
                message = excluded.message,
                enabled = 1,
                card_template = excluded.card_template
            """,
            (guild_id, channel_id, message, template),
        )

    async def _disable(self, table: str, guild_id: int) -> bool:
        cursor = await self.db.execute(
            f"UPDATE {table} SET enabled = 0 WHERE guild_id = ? AND enabled = 1",
            (guild_id,),
        )
        return cursor.rowcount > 0
