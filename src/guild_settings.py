"""Per-guild key/value settings shared by feature modules.

The config module writes this table through a guided panel; other modules read
the keys they care about (log channel, ticket category, GitHub feed, ...).
"""

from __future__ import annotations

from typing import Any

from database import Database

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id INTEGER NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (guild_id, key)
);
"""


class GuildSettings:
    """Small typed facade over the ``guild_settings`` table."""

    def __init__(self, database: Database) -> None:
        self.db = database

    async def ensure_schema(self) -> None:
        await self.db.execute(SCHEMA)

    async def get(self, guild_id: int, key: str, default: str | None = None) -> str | None:
        row = await self.db.fetchone(
            "SELECT value FROM guild_settings WHERE guild_id = ? AND key = ?",
            (guild_id, key),
        )
        return str(row["value"]) if row is not None else default

    async def get_int(self, guild_id: int, key: str, default: int | None = None) -> int | None:
        value = await self.get(guild_id, key)
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            return default

    async def get_list(self, guild_id: int, key: str) -> list[str]:
        value = await self.get(guild_id, key)
        if not value:
            return []
        return [item.strip() for item in value.split(",") if item.strip()]

    async def set(self, guild_id: int, key: str, value: Any | None) -> None:
        if value is None or value == "":
            await self.db.execute(
                "DELETE FROM guild_settings WHERE guild_id = ? AND key = ?",
                (guild_id, key),
            )
            return
        await self.db.execute(
            """
            INSERT INTO guild_settings (guild_id, key, value)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id, key) DO UPDATE SET
                value = excluded.value,
                updated_at = CURRENT_TIMESTAMP
            """,
            (guild_id, key, str(value)),
        )

    async def all(self, guild_id: int) -> dict[str, str]:
        rows = await self.db.fetchall(
            "SELECT key, value FROM guild_settings WHERE guild_id = ?",
            (guild_id,),
        )
        return {str(row["key"]): str(row["value"]) for row in rows}
