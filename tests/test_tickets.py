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


async def test_form_questions_and_staff_stats(database) -> None:
    await database.migrate("tickets", MIGRATIONS)
    repo = TicketRepository(database)

    first = await repo.add_question(1, "Topic", "What do you need?", True, False)
    second = await repo.add_question(1, "Details", None, False, True)
    assert (first.position, second.position) == (1, 2)
    assert [question.label for question in await repo.questions(1)] == ["Topic", "Details"]

    assert await repo.remove_question(1, 1) is True
    remaining = await repo.questions(1)
    assert [(question.position, question.label) for question in remaining] == [(1, "Details")]
    assert await repo.remove_question(1, 5) is False

    await repo.create(1, 100, 42, 1, form_data='[["Details", "A long answer"]]')
    ticket = await repo.get_by_channel(100)
    assert ticket is not None
    assert ticket.form_data == '[["Details", "A long answer"]]'
    assert await repo.claim(100, 7) is True
    assert await repo.close(100, 9) is True

    stats = await repo.stats(1)
    assert (stats.total, stats.open, stats.closed, stats.claimed) == (1, 0, 1, 1)
    assert stats.claims == [(7, 1)]
    assert stats.closes == [(9, 1)]
    await repo.clear_questions(1)
    assert await repo.questions(1) == []


def test_html_transcript_escapes_content_and_includes_form() -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from modules.tickets.repository import Ticket
    from modules.tickets.transcript import render_html

    ticket = Ticket(
        id=1,
        guild_id=1,
        channel_id=100,
        user_id=42,
        number=1,
        status="closed",
        claimed_by=7,
        closed_by=9,
        form_data='[["Topic", "Help"]]',
        created_at="2026-12-03 10:00:00",
    )
    author = SimpleNamespace(
        display_avatar=SimpleNamespace(url="https://example.com/avatar.png"),
        display_name="Alice",
    )
    message = SimpleNamespace(
        created_at=datetime.now(UTC),
        author=author,
        content="<script>alert(1)</script>",
        attachments=[],
        embeds=[],
    )
    rendered = render_html(SimpleNamespace(name="Test server"), ticket, [message])
    assert "Ticket #0001" in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "<dt>Topic</dt>" in rendered
    assert "Help" in rendered
