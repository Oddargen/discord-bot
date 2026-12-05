"""Persistence for server growth snapshots."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class Snapshot:
    id: int
    guild_id: int
    captured_at: str
    members: int
    text_channels: int
    voice_channels: int
    roles: int
    boosts: int


class StatsRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def add(
        self,
        guild_id: int,
        *,
        members: int,
        text_channels: int,
        voice_channels: int,
        roles: int,
        boosts: int,
    ) -> int:
        value = await self.db.fetchval(
            """
            INSERT INTO stats_snapshots
                (guild_id, members, text_channels, voice_channels, roles, boosts)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (guild_id, members, text_channels, voice_channels, roles, boosts),
        )
        return int(value)

    async def history(self, guild_id: int, days: int = 30) -> list[Snapshot]:
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, captured_at, members, text_channels,
                   voice_channels, roles, boosts
            FROM stats_snapshots
            WHERE guild_id = ? AND captured_at >= datetime('now', ?)
            ORDER BY captured_at, id
            """,
            (guild_id, f"-{days} days"),
        )
        return [self._snapshot(row) for row in rows]

    async def latest(self, guild_id: int) -> Snapshot | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, captured_at, members, text_channels,
                   voice_channels, roles, boosts
            FROM stats_snapshots
            WHERE guild_id = ?
            ORDER BY captured_at DESC, id DESC
            LIMIT 1
            """,
            (guild_id,),
        )
        return self._snapshot(row) if row is not None else None

    async def prune(self, days: int = 365) -> None:
        await self.db.execute(
            "DELETE FROM stats_snapshots WHERE captured_at < datetime('now', ?)",
            (f"-{days} days",),
        )

    @staticmethod
    def _snapshot(row: object) -> Snapshot:
        data = dict(row)  # type: ignore[arg-type]
        return Snapshot(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            captured_at=str(data["captured_at"]),
            members=int(data["members"]),
            text_channels=int(data["text_channels"]),
            voice_channels=int(data["voice_channels"]),
            roles=int(data["roles"]),
            boosts=int(data["boosts"]),
        )
