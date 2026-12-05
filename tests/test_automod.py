"""Automod persistence and pure filters."""

from __future__ import annotations

from modules.automod.migrations import MIGRATIONS
from modules.automod.repository import AutomodConfig, AutomodRepository
from modules.automod.rules import SpamTracker, caps_ratio, detect_violations, has_invite, has_link


async def test_automod_config_and_exemptions(database) -> None:
    await database.migrate("automod", MIGRATIONS)
    repo = AutomodRepository(database)

    config = await repo.get(1)
    assert config == AutomodConfig(guild_id=1)
    assert config.enabled is False

    config = await repo.update(1, enabled=True, links_enabled=True, mention_limit=3)
    assert config.enabled is True
    assert config.links_enabled is True
    assert config.mention_limit == 3
    assert (await repo.get(1)).enabled is True

    assert await repo.add_exempt_channel(1, 10) is True
    assert await repo.add_exempt_channel(1, 10) is False
    assert await repo.list_exempt_channels(1) == [10]
    assert await repo.remove_exempt_channel(1, 10) is True
    assert await repo.remove_exempt_channel(1, 10) is False

    assert await repo.add_exempt_role(1, 20) is True
    assert await repo.add_exempt_role(1, 20) is False
    assert await repo.list_exempt_roles(1) == [20]
    assert await repo.remove_exempt_role(1, 20) is True
    assert await repo.remove_exempt_role(1, 20) is False


def test_automod_rules() -> None:
    config = AutomodConfig(guild_id=1, links_enabled=True)
    assert has_invite("join https://discord.gg/abc")
    assert has_link("see https://example.com")
    assert caps_ratio("HELLO world") == 0.5

    assert detect_violations(
        "join https://discord.gg/abc",
        mention_count=0,
        mention_everyone=False,
        config=config,
    ) == ["invite link", "link"]
    assert detect_violations(
        "hello @everyone",
        mention_count=1,
        mention_everyone=True,
        config=config,
    ) == ["mass mention"]
    assert detect_violations(
        "THIS IS A VERY LOUD MESSAGE",
        mention_count=0,
        mention_everyone=False,
        config=config,
    ) == ["excessive caps"]
    assert (
        detect_violations(
            "normal message",
            mention_count=0,
            mention_everyone=False,
            config=config,
        )
        == []
    )


def test_raid_mode_tightens_limits() -> None:
    config = AutomodConfig(guild_id=1, raid_mode=True)
    effective = config.effective()
    assert effective.spam_limit <= 3
    assert effective.mention_limit <= 3
    assert effective.caps_percent <= 60
    assert effective.invites_enabled is True


def test_spam_tracker_window() -> None:
    tracker = SpamTracker()
    assert tracker.hit(1, 2, limit=3, window=10, now=100.0) is False
    assert tracker.hit(1, 2, limit=3, window=10, now=101.0) is False
    assert tracker.hit(1, 2, limit=3, window=10, now=102.0) is True
    tracker.reset(1, 2)
    assert tracker.hit(1, 2, limit=3, window=10, now=200.0) is False
    assert tracker.hit(1, 2, limit=3, window=10, now=211.0) is False
