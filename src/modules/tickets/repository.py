"""Persistence for tickets, form questions and staff statistics."""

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
    closed_by: int | None
    form_data: str | None
    created_at: str


@dataclass(frozen=True, slots=True)
class TicketQuestion:
    position: int
    label: str
    placeholder: str | None
    required: bool
    paragraph: bool


@dataclass(frozen=True, slots=True)
class TicketStats:
    total: int
    open: int
    closed: int
    claimed: int
    claims: list[tuple[int, int]]
    closes: list[tuple[int, int]]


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

    async def create(
        self,
        guild_id: int,
        channel_id: int,
        user_id: int,
        number: int,
        *,
        form_data: str | None = None,
    ) -> None:
        await self.db.execute(
            """
            INSERT INTO tickets (guild_id, channel_id, user_id, number, form_data)
            VALUES (?, ?, ?, ?, ?)
            """,
            (guild_id, channel_id, user_id, number, form_data),
        )

    async def get_by_channel(self, channel_id: int) -> Ticket | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, channel_id, user_id, number, status, claimed_by,
                   closed_by, form_data, created_at
            FROM tickets WHERE channel_id = ?
            """,
            (channel_id,),
        )
        return self._ticket(row)

    async def get_open_for_user(self, guild_id: int, user_id: int) -> Ticket | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, channel_id, user_id, number, status, claimed_by,
                   closed_by, form_data, created_at
            FROM tickets
            WHERE guild_id = ? AND user_id = ? AND status = 'open'
            ORDER BY id DESC LIMIT 1
            """,
            (guild_id, user_id),
        )
        return self._ticket(row)

    async def close(self, channel_id: int, closed_by: int | None = None) -> bool:
        cursor = await self.db.execute(
            """
            UPDATE tickets
            SET status = 'closed', closed_at = CURRENT_TIMESTAMP,
                closed_by = COALESCE(?, closed_by)
            WHERE channel_id = ? AND status = 'open'
            """,
            (closed_by, channel_id),
        )
        return cursor.rowcount > 0

    async def claim(self, channel_id: int, user_id: int) -> bool:
        cursor = await self.db.execute(
            "UPDATE tickets SET claimed_by = ? WHERE channel_id = ? AND status = 'open'",
            (user_id, channel_id),
        )
        return cursor.rowcount > 0

    async def questions(self, guild_id: int) -> list[TicketQuestion]:
        rows = await self.db.fetchall(
            """
            SELECT position, label, placeholder, required, paragraph
            FROM ticket_form_questions
            WHERE guild_id = ?
            ORDER BY position
            """,
            (guild_id,),
        )
        return [
            TicketQuestion(
                position=int(row["position"]),
                label=str(row["label"]),
                placeholder=str(row["placeholder"]) if row["placeholder"] else None,
                required=bool(row["required"]),
                paragraph=bool(row["paragraph"]),
            )
            for row in rows
        ]

    async def add_question(
        self,
        guild_id: int,
        label: str,
        placeholder: str | None,
        required: bool,
        paragraph: bool,
    ) -> TicketQuestion:
        rows = await self.questions(guild_id)
        position = len(rows) + 1
        await self.db.execute(
            """
            INSERT INTO ticket_form_questions
                (guild_id, position, label, placeholder, required, paragraph)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (guild_id, position, label, placeholder, int(required), int(paragraph)),
        )
        return TicketQuestion(position, label, placeholder, required, paragraph)

    async def remove_question(self, guild_id: int, position: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM ticket_form_questions WHERE guild_id = ? AND position = ?",
            (guild_id, position),
        )
        if cursor.rowcount == 0:
            return False
        rows = await self.questions(guild_id)
        for index, question in enumerate(rows, start=1):
            if question.position != index:
                await self.db.execute(
                    """
                    UPDATE ticket_form_questions SET position = ?
                    WHERE guild_id = ? AND position = ?
                    """,
                    (index, guild_id, question.position),
                )
        return True

    async def clear_questions(self, guild_id: int) -> None:
        await self.db.execute(
            "DELETE FROM ticket_form_questions WHERE guild_id = ?",
            (guild_id,),
        )

    async def stats(self, guild_id: int) -> TicketStats:
        row = await self.db.fetchone(
            """
            SELECT COUNT(*) AS total,
                   COALESCE(SUM(status = 'open'), 0) AS open,
                   COALESCE(SUM(status = 'closed'), 0) AS closed,
                   COALESCE(SUM(claimed_by IS NOT NULL), 0) AS claimed
            FROM tickets WHERE guild_id = ?
            """,
            (guild_id,),
        )
        claim_rows = await self.db.fetchall(
            """
            SELECT claimed_by, COUNT(*) AS amount
            FROM tickets
            WHERE guild_id = ? AND claimed_by IS NOT NULL
            GROUP BY claimed_by
            ORDER BY amount DESC, claimed_by
            """,
            (guild_id,),
        )
        close_rows = await self.db.fetchall(
            """
            SELECT closed_by, COUNT(*) AS amount
            FROM tickets
            WHERE guild_id = ? AND closed_by IS NOT NULL
            GROUP BY closed_by
            ORDER BY amount DESC, closed_by
            """,
            (guild_id,),
        )
        return TicketStats(
            total=int(row["total"]) if row is not None else 0,
            open=int(row["open"]) if row is not None else 0,
            closed=int(row["closed"]) if row is not None else 0,
            claimed=int(row["claimed"]) if row is not None else 0,
            claims=[(int(item["claimed_by"]), int(item["amount"])) for item in claim_rows],
            closes=[(int(item["closed_by"]), int(item["amount"])) for item in close_rows],
        )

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
            closed_by=int(data["closed_by"]) if data["closed_by"] is not None else None,
            form_data=str(data["form_data"]) if data["form_data"] else None,
            created_at=str(data["created_at"]),
        )
