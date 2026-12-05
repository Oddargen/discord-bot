"""Repositories owned by the example modules."""

from __future__ import annotations

from database import Database
from modules.moderation.migrations import MIGRATIONS as MODERATION_MIGRATIONS
from modules.moderation.repository import LockSnapshot, ModerationRepository
from modules.tags.migrations import MIGRATIONS as TAGS_MIGRATIONS
from modules.tags.repository import TagRepository
from modules.welcome.migrations import MIGRATIONS as WELCOME_MIGRATIONS
from modules.welcome.repository import WelcomeRepository


async def test_moderation_warnings(database: Database) -> None:
    await database.migrate("moderation", MODERATION_MIGRATIONS)
    repo = ModerationRepository(database)

    assert await repo.count_warnings(1, 2) == 0
    warning_id = await repo.add_warning(1, 2, 3, "spam")
    assert warning_id > 0
    await repo.add_warning(1, 2, 3, "flood")

    entries = await repo.list_warnings(1, 2)
    assert [entry.reason for entry in entries] == ["flood", "spam"]
    assert entries[0].created_at.tzinfo is not None
    assert await repo.count_warnings(1, 2) == 2
    assert await repo.list_warnings(1, 999) == []

    assert await repo.clear_warnings(1, 2) == 2
    assert await repo.count_warnings(1, 2) == 0


async def test_moderation_log_channel(database: Database) -> None:
    await database.migrate("moderation", MODERATION_MIGRATIONS)
    repo = ModerationRepository(database)

    assert await repo.get_log_channel(1) is None
    await repo.set_log_channel(1, 123)
    assert await repo.get_log_channel(1) == 123
    await repo.set_log_channel(1, 456)
    assert await repo.get_log_channel(1) == 456
    await repo.set_log_channel(1, None)
    assert await repo.get_log_channel(1) is None


async def test_moderation_cases_and_locks(database: Database) -> None:
    await database.migrate("moderation", MODERATION_MIGRATIONS)
    repo = ModerationRepository(database)

    case = await repo.add_case(1, "warn", 2, 3, "spam")
    assert case.case_number == 1
    assert case.action == "warn"
    warning_id = await repo.add_warning(1, 2, 3, "spam", case_id=case.id)
    await repo.link_warning_case(warning_id, case.id)

    entries = await repo.list_warnings(1, 2)
    assert entries[0].case_number == 1
    assert await repo.get_case(1, 1) is not None
    assert await repo.get_case(1, 99) is None
    assert [item.case_number for item in await repo.list_cases(1, user_id=2)] == [1]

    assert await repo.set_case_reason(1, 1, "spam repeat") is True
    assert (await repo.get_case(1, 1)).reason == "spam repeat"  # type: ignore[union-attr]
    assert (await repo.list_warnings(1, 2))[0].reason == "spam repeat"
    assert await repo.set_case_reason(1, 99, "missing") is False

    snapshots = [
        LockSnapshot("lock-1", 10, 20, "role", False, 0, 0),
        LockSnapshot("lock-1", 10, 21, "member", True, 4, 8),
    ]
    await repo.save_lock(1, "channel:10", "lock-1", snapshots)
    state = await repo.get_lock_state(1, "channel:10")
    assert state is not None
    assert state.lock_id == "lock-1"
    assert len(await repo.get_lock_snapshots("lock-1")) == 2
    await repo.delete_lock(1, "channel:10", "lock-1")
    assert await repo.get_lock_state(1, "channel:10") is None
    assert await repo.get_lock_snapshots("lock-1") == []


async def test_tags(database: Database) -> None:
    await database.migrate("tags", TAGS_MIGRATIONS)
    repo = TagRepository(database)

    assert await repo.create(1, "rules", "Be nice", 10) is True
    assert await repo.create(1, "rules", "Doublon", 10) is False

    tag = await repo.get(1, "rules")
    assert tag is not None
    assert tag.content == "Be nice"
    assert tag.owner_id == 10
    assert tag.uses == 0

    await repo.increment_uses(1, "rules")
    assert (await repo.get(1, "rules")).uses == 1  # type: ignore[union-attr]

    assert [entry.name for entry in await repo.list_tags(1)] == ["rules"]
    assert await repo.search_names(1, "rul") == ["rules"]
    assert await repo.search_names(1, "zzz") == []
    assert await repo.get(2, "rules") is None

    assert await repo.delete(1, "rules") is True
    assert await repo.delete(1, "rules") is False
    assert await repo.get(1, "rules") is None


async def test_welcome_config(database: Database) -> None:
    await database.migrate("welcome", WELCOME_MIGRATIONS)
    repo = WelcomeRepository(database)

    assert await repo.get(1) is None
    await repo.set(1, 42, "Welcome {member}")
    config = await repo.get(1)
    assert config is not None
    assert (config.channel_id, config.message, config.enabled) == (42, "Welcome {member}", True)
    assert config.template == "aurora"

    await repo.set(1, 43, "Salut")
    assert (await repo.get(1)).channel_id == 43  # type: ignore[union-attr]
    await repo.set(1, 44, "hello", template="sunset")
    assert (await repo.get(1)).template == "sunset"  # type: ignore[union-attr]

    assert await repo.disable(1) is True
    assert (await repo.get(1)).enabled is False  # type: ignore[union-attr]
    assert await repo.disable(1) is False

    assert await repo.get_leave(1) is None
    await repo.set_leave(1, 44, "{member} left")
    leave = await repo.get_leave(1)
    assert leave is not None
    assert (leave.channel_id, leave.message, leave.enabled) == (44, "{member} left", True)
    assert leave.template == "aurora"
    await repo.set_leave(1, 45, "bye", template="minimal")
    assert (await repo.get_leave(1)).template == "minimal"  # type: ignore[union-attr]
    assert await repo.disable_leave(1) is True
    assert await repo.disable_leave(1) is False

    assert await repo.get_boost(1) is None
    await repo.set_boost(1, 45, "Thanks {member}")
    boost = await repo.get_boost(1)
    assert boost is not None
    assert (boost.channel_id, boost.message, boost.enabled) == (45, "Thanks {member}", True)
    assert boost.template == "aurora"
    await repo.set_boost(1, 46, "thanks", template="neon")
    assert (await repo.get_boost(1)).template == "neon"  # type: ignore[union-attr]
    assert await repo.disable_boost(1) is True
    assert await repo.disable_boost(1) is False
