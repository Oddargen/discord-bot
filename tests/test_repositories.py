"""Repositories owned by the example modules."""

from __future__ import annotations

from discord_bot.database import Database
from discord_bot.modules.moderation.migrations import MIGRATIONS as MODERATION_MIGRATIONS
from discord_bot.modules.moderation.repository import ModerationRepository
from discord_bot.modules.tags.migrations import MIGRATIONS as TAGS_MIGRATIONS
from discord_bot.modules.tags.repository import TagRepository
from discord_bot.modules.welcome.migrations import MIGRATIONS as WELCOME_MIGRATIONS
from discord_bot.modules.welcome.repository import WelcomeRepository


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

    await repo.set(1, 43, "Salut")
    assert (await repo.get(1)).channel_id == 43  # type: ignore[union-attr]

    assert await repo.disable(1) is True
    assert (await repo.get(1)).enabled is False  # type: ignore[union-attr]
    assert await repo.disable(1) is False
