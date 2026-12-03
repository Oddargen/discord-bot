"""Autorole, leveling, suggestions and reminders persistence."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from modules.extras.migrations import MIGRATIONS
from modules.extras.repository import (
    AutoroleRepository,
    GiveawayRepository,
    LevelingRepository,
    ReactionRoleRepository,
    ReminderRepository,
    SuggestionRepository,
)


async def test_autoroles(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = AutoroleRepository(database)

    assert await repo.add(1, 10) is True
    assert await repo.add(1, 10) is False
    assert await repo.list(1) == [10]
    assert await repo.remove(1, 10) is True
    assert await repo.remove(1, 10) is False
    assert await repo.list(1) == []


async def test_leveling(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = LevelingRepository(database)

    assert LevelingRepository.level_for(0) == 0
    assert LevelingRepository.level_for(100) == 1
    assert LevelingRepository.level_for(400) == 2
    assert LevelingRepository.xp_for_level(3) == 900

    assert (await repo.config(1))["enabled"] is False
    await repo.set_config(1, enabled=True, channel_id=50)
    config = await repo.config(1)
    assert config["enabled"] is True
    assert config["channel_id"] == 50

    old, new, xp = await repo.add_xp(1, 42, 120, datetime.now(UTC).isoformat())
    assert (old, new, xp) == (0, 1, 120)
    assert (await repo.get(1, 42))["level"] == 1
    assert await repo.rank(1, 42) == 1

    await repo.add_xp(1, 43, 500, datetime.now(UTC).isoformat())
    assert await repo.rank(1, 42) == 2
    board = await repo.leaderboard(1)
    assert [row["user_id"] for row in board] == [43, 42]


async def test_suggestions(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = SuggestionRepository(database)

    await repo.create(1, 100, 50, 42, "Add a music module")
    assert await repo.get(1, 100) is not None
    assert await repo.vote(1, 100, 7, 1) == (1, 0)
    assert await repo.vote(1, 100, 7, -1) == (0, 1)
    assert await repo.vote(1, 100, 7, -1) == (0, 0)
    assert await repo.vote(1, 100, 8, 1) == (1, 0)
    assert await repo.set_status(1, 100, "approved") is True
    suggestion = await repo.get(1, 100)
    assert suggestion is not None
    assert suggestion["status"] == "approved"


async def test_reminders(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = ReminderRepository(database)

    past = datetime.now(UTC) - timedelta(minutes=1)
    future = datetime.now(UTC) + timedelta(hours=1)
    due_id = await repo.create(42, 1, 50, "due", past)
    future_id = await repo.create(42, 1, 50, "future", future)
    assert due_id > 0
    assert future_id > 0

    due = await repo.due(datetime.now(UTC).isoformat())
    assert [row["id"] for row in due] == [due_id]
    assert len(await repo.list(42)) == 2
    assert await repo.delete(due_id, 42) is True
    assert await repo.delete(due_id, 42) is False
    await repo.delete_id(future_id)
    assert await repo.list(42) == []


async def test_reaction_roles(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = ReactionRoleRepository(database)

    await repo.add(1, 100, 50, "👍", 10)
    mapping = await repo.get(1, 100, "👍")
    assert mapping is not None
    assert mapping["role_id"] == 10
    assert len(await repo.list(1)) == 1
    assert await repo.remove(1, 100, "👍") is True
    assert await repo.remove(1, 100, "👍") is False


async def test_giveaways(database) -> None:
    await database.migrate("extras", MIGRATIONS)
    repo = GiveawayRepository(database)

    past = datetime.now(UTC) - timedelta(minutes=1)
    future = datetime.now(UTC) + timedelta(hours=1)
    await repo.create(1, 100, 50, "Nitro", 2, 42, future)
    giveaway = await repo.get(1, 100)
    assert giveaway is not None
    assert giveaway["prize"] == "Nitro"
    assert giveaway["winners"] == 2
    assert giveaway["ended"] is False

    assert await repo.enter(1, 100, 7) is True
    assert await repo.enter(1, 100, 7) is False
    assert await repo.entries(1, 100) == [7]
    assert await repo.due(datetime.now(UTC).isoformat()) == []

    await repo.create(1, 101, 50, "Past", 1, 42, past)
    due = await repo.due(datetime.now(UTC).isoformat())
    assert [row["message_id"] for row in due] == [101]

    await repo.set_ended(1, 100)
    ended = await repo.get(1, 100)
    assert ended is not None
    assert ended["ended"] is True
