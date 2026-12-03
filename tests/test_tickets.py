"""Ticket numbering, claims and lifecycle."""

from __future__ import annotations

from modules.tickets.migrations import MIGRATIONS
from modules.tickets.repository import TicketRepository


async def test_numbering_and_lifecycle(database) -> None:
    await database.migrate("tickets", MIGRATIONS)
    repo = TicketRepository(database)

    assert await repo.next_number(1) == 1
    assert await repo.next_number(1) == 2
    assert await repo.next_number(2) == 1

    await repo.create(1, 100, 42, 1)
    ticket = await repo.get_by_channel(100)
    assert ticket is not None
    assert ticket.number == 1
    assert ticket.user_id == 42
    assert ticket.status == "open"
    assert ticket.claimed_by is None
    assert await repo.get_open_for_user(1, 42) is not None

    assert await repo.claim(100, 7) is True
    claimed = await repo.get_by_channel(100)
    assert claimed is not None
    assert claimed.claimed_by == 7

    assert await repo.close(100) is True
    assert await repo.close(100) is False
    assert await repo.get_open_for_user(1, 42) is None


async def test_open_ticket_is_scoped_to_guild_and_user(database) -> None:
    await database.migrate("tickets", MIGRATIONS)
    repo = TicketRepository(database)
    await repo.create(1, 100, 42, 1)
    assert await repo.get_open_for_user(1, 43) is None
    assert await repo.get_open_for_user(2, 42) is None
