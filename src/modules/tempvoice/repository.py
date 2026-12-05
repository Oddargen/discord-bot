"""Persistence for temporary voice channel ownership."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class TempVoiceChannel:
    channel_id: int
    guild_id: int
    owner_id: int
    created_at: str


class TempVoiceRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def create(self, channel_id: int, guild_id: int, owner_id: int) -> None:
        await self.db.execute(
            """
            INSERT INTO tempvoice_channels (channel_id, guild_id, owner_id)
            VALUES (?, ?, ?)
            """,
            (channel_id, guild_id, owner_id),
        )

    async def get(self, channel_id: int) -> TempVoiceChannel | None:
        row = await self.db.fetchone(
            """
            SELECT channel_id, guild_id, owner_id, created_at
            FROM tempvoice_channels WHERE channel_id = ?
            """,
            (channel_id,),
        )
        return self._record(row)

    async def get_by_owner(self, guild_id: int, owner_id: int) -> TempVoiceChannel | None:
        row = await self.db.fetchone(
            """
            SELECT channel_id, guild_id, owner_id, created_at
            FROM tempvoice_channels
            WHERE guild_id = ? AND owner_id = ?
            ORDER BY channel_id DESC LIMIT 1
            """,
            (guild_id, owner_id),
        )
        return self._record(row)

    async def delete(self, channel_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM tempvoice_channels WHERE channel_id = ?",
            (channel_id,),
        )
        return cursor.rowcount > 0

    async def count(self, guild_id: int) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM tempvoice_channels WHERE guild_id = ?",
            (guild_id,),
        )
        return int(value or 0)

    @staticmethod
    def _record(row: object) -> TempVoiceChannel | None:
        if row is None:
            return None
        data = dict(row)  # type: ignore[arg-type]
        return TempVoiceChannel(
            channel_id=int(data["channel_id"]),
            guild_id=int(data["guild_id"]),
            owner_id=int(data["owner_id"]),
            created_at=str(data["created_at"]),
        )
