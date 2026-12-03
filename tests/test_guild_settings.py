"""Per-guild settings used by config, logs, tickets, GitHub and stats."""

from __future__ import annotations

from guild_settings import GuildSettings


async def test_set_get_and_delete(database) -> None:
    settings = GuildSettings(database)
    await settings.ensure_schema()
    assert await settings.get(1, "log_channel_id") is None
    await settings.set(1, "log_channel_id", 12345)
    assert await settings.get(1, "log_channel_id") == "12345"
    assert await settings.get_int(1, "log_channel_id") == 12345
    await settings.set(1, "log_channel_id", None)
    assert await settings.get(1, "log_channel_id") is None


async def test_lists_and_all(database) -> None:
    settings = GuildSettings(database)
    await settings.ensure_schema()
    await settings.set(1, "github_repos", "Oddargen/discord-bot, foo/bar")
    assert await settings.get_list(1, "github_repos") == ["Oddargen/discord-bot", "foo/bar"]
    assert await settings.all(1) == {"github_repos": "Oddargen/discord-bot, foo/bar"}
    await settings.set(1, "github_repos", "")
    assert await settings.get_list(1, "github_repos") == []


async def test_guilds_are_isolated(database) -> None:
    settings = GuildSettings(database)
    await settings.ensure_schema()
    await settings.set(1, "log_channel_id", 1)
    await settings.set(2, "log_channel_id", 2)
    assert await settings.get_int(1, "log_channel_id") == 1
    assert await settings.get_int(2, "log_channel_id") == 2
