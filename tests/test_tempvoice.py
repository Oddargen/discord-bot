"""Temporary voice channel ownership persistence."""

from __future__ import annotations

from modules.tempvoice.migrations import MIGRATIONS
from modules.tempvoice.repository import TempVoiceRepository


async def test_tempvoice_ownership(database) -> None:
    await database.migrate("tempvoice", MIGRATIONS)
    repo = TempVoiceRepository(database)

    await repo.create(100, 1, 42)
    record = await repo.get(100)
    assert record is not None
    assert record.owner_id == 42
    assert (await repo.get_by_owner(1, 42)) is not None
    assert (await repo.get_by_owner(2, 42)) is None
    assert await repo.count(1) == 1

    assert await repo.delete(100) is True
    assert await repo.delete(100) is False
    assert await repo.get(100) is None
