"""Persistence for server growth snapshots."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from database import Database


@dataclass(frozen=True, slots=True)
class InviteJoin:
    id: int
    guild_id: int
    user_id: int
    inviter_id: int | None
    code: str | None
    joined_at: datetime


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

    async def add_invite_join(
        self,
        guild_id: int,
        user_id: int,
        inviter_id: int | None,
        code: str | None,
    ) -> int:
        value = await self.db.fetchval(
            """
            INSERT INTO stats_invite_joins (guild_id, user_id, inviter_id, code, joined_at)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (guild_id, user_id, inviter_id, code, datetime.now(UTC).isoformat()),
        )
        return int(value)

    async def invite_count(self, guild_id: int, inviter_id: int) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM stats_invite_joins WHERE guild_id = ? AND inviter_id = ?",
            (guild_id, inviter_id),
        )
        return int(value or 0)

    async def invited_by(self, guild_id: int, user_id: int) -> InviteJoin | None:
        row = await self.db.fetchone(
            """
            SELECT * FROM stats_invite_joins
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (guild_id, user_id),
        )
        return self._invite(row) if row is not None else None

    async def recent_invites(
        self, guild_id: int, inviter_id: int, *, limit: int = 5
    ) -> list[InviteJoin]:
        rows = await self.db.fetchall(
            """
            SELECT * FROM stats_invite_joins
            WHERE guild_id = ? AND inviter_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (guild_id, inviter_id, limit),
        )
        return [self._invite(row) for row in rows]

    async def top_inviters(self, guild_id: int, *, limit: int = 10) -> list[tuple[int, int]]:
        rows = await self.db.fetchall(
            """
            SELECT inviter_id, COUNT(*) AS joins
            FROM stats_invite_joins
            WHERE guild_id = ? AND inviter_id IS NOT NULL
            GROUP BY inviter_id
            ORDER BY joins DESC, inviter_id
            LIMIT ?
            """,
            (guild_id, limit),
        )
        return [(int(row["inviter_id"]), int(row["joins"])) for row in rows]

    async def prune(self, days: int = 365) -> None:
        await self.db.execute(
            "DELETE FROM stats_snapshots WHERE captured_at < datetime('now', ?)",
            (f"-{days} days",),
        )

    @staticmethod
    def _invite(row: object) -> InviteJoin:
        data = dict(row)  # type: ignore[arg-type]
        return InviteJoin(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            user_id=int(data["user_id"]),
            inviter_id=int(data["inviter_id"]) if data["inviter_id"] is not None else None,
            code=str(data["code"]) if data["code"] is not None else None,
            joined_at=datetime.fromisoformat(data["joined_at"]),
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
