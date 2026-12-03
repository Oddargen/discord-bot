"""Persistence for tickets and their per-guild numbering."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class Ticket:
    id: int
    guild_id: int
    channel_id: int
    user_id: int
    number: int
    status: str
    claimed_by: int | None
    created_at: str


class TicketRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def next_number(self, guild_id: int) -> int:
        value = await self.db.fetchval(
            """
            INSERT INTO ticket_counters (guild_id, next_number)
            VALUES (?, 1)
            ON CONFLICT(guild_id) DO UPDATE SET next_number = next_number + 1
            RETURNING next_number
            """,
            (guild_id,),
        )
        return int(value)

    async def create(self, guild_id: int, channel_id: int, user_id: int, number: int) -> None:
        await self.db.execute(
            "INSERT INTO tickets (guild_id, channel_id, user_id, number) VALUES (?, ?, ?, ?)",
            (guild_id, channel_id, user_id, number),
        )

    async def get_by_channel(self, channel_id: int) -> Ticket | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, channel_id, user_id, number, status, claimed_by, created_at
            FROM tickets WHERE channel_id = ?
            """,
            (channel_id,),
        )
        return self._ticket(row)

    async def get_open_for_user(self, guild_id: int, user_id: int) -> Ticket | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, channel_id, user_id, number, status, claimed_by, created_at
            FROM tickets
            WHERE guild_id = ? AND user_id = ? AND status = 'open'
            ORDER BY id DESC LIMIT 1
            """,
            (guild_id, user_id),
        )
        return self._ticket(row)

    async def close(self, channel_id: int) -> bool:
        cursor = await self.db.execute(
            """
            UPDATE tickets SET status = 'closed', closed_at = CURRENT_TIMESTAMP
            WHERE channel_id = ? AND status = 'open'
            """,
            (channel_id,),
        )
        return cursor.rowcount > 0

    async def claim(self, channel_id: int, user_id: int) -> bool:
        cursor = await self.db.execute(
            "UPDATE tickets SET claimed_by = ? WHERE channel_id = ? AND status = 'open'",
            (user_id, channel_id),
        )
        return cursor.rowcount > 0

    @staticmethod
    def _ticket(row: object) -> Ticket | None:
        if row is None:
            return None
        data = dict(row)  # type: ignore[arg-type]
        return Ticket(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            channel_id=int(data["channel_id"]),
            user_id=int(data["user_id"]),
            number=int(data["number"]),
            status=str(data["status"]),
            claimed_by=int(data["claimed_by"]) if data["claimed_by"] is not None else None,
            created_at=str(data["created_at"]),
        )
