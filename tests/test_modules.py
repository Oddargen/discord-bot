"""The bot loads every shipped module and can hot-swap them at runtime."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from bot import DiscordBot
from config import Settings
from errors import ModuleError

EXPECTED_TOP_LEVEL = {
    "about",
    "ai",
    "automod",
    "autorole",
    "ban",
    "case",
    "clearwarnings",
    "config",
    "embed",
    "github",
    "giveaway",
    "help",
    "kick",
    "leveling",
    "lock-channel",
    "lock-server",
    "logs",
    "modlog",
    "module",
    "monitor",
    "nick",
    "ping",
    "purge",
    "reactionrole",
    "reminder",
    "slowmode",
    "stats",
    "suggestion",
    "sync",
    "tag",
    "tempvoice",
    "ticket",
    "timeout",
    "unban",
    "unlock-channel",
    "unlock-server",
    "untimeout",
    "uptime",
    "utility",
    "warn",
    "warnings",
    "welcome",
    "customcommand",
    "autoresponder",
}


@pytest.fixture
async def bot(settings: Settings) -> AsyncIterator[DiscordBot]:
    instance = DiscordBot(settings)
    await instance.setup_hook()
    try:
        yield instance
    finally:
        await instance.close()


def command_names(bot: DiscordBot) -> set[str]:
    return {command.name for command in bot.tree.get_commands()}


async def test_all_modules_load(bot: DiscordBot) -> None:
    assert set(bot.loaded_modules) == {
        "admin",
        "ai_chat",
        "automod",
        "config",
        "custom",
        "extras",
        "github",
        "logs",
        "meta",
        "moderation",
        "monitor",
        "stats",
        "tags",
        "tempvoice",
        "tickets",
        "welcome",
    }
    assert command_names(bot) == EXPECTED_TOP_LEVEL


async def test_new_command_groups_are_registered(bot: DiscordBot) -> None:
    groups = {command.name: command for command in bot.tree.get_commands()}
    ticket = groups["ticket"]
    assert {"form", "stats"} <= {child.name for child in ticket.commands}
    form = next(child for child in ticket.commands if child.name == "form")
    assert {"add", "remove", "list", "clear"} <= {child.name for child in form.commands}
    stats = groups["stats"]
    assert {"growth", "invites", "topinvites", "voice"} <= {child.name for child in stats.commands}
    automod = groups["automod"]
    assert {"status", "enable", "disable", "config", "raid", "log", "exempt"} <= {
        child.name for child in automod.commands
    }
    cases = groups["case"]
    assert {"view", "history", "reason"} <= {child.name for child in cases.commands}
    logs = groups["logs"]
    assert {"channel", "disable", "status", "webhook"} <= {child.name for child in logs.commands}
    webhook = next(child for child in logs.commands if child.name == "webhook")
    assert {"set", "disable", "status", "test"} <= {child.name for child in webhook.commands}
    welcome = groups["welcome"]
    assert {"setup", "set", "disable", "show", "leave", "boost", "panel"} <= {
        child.name for child in welcome.commands
    }
    assert {"setup", "disable", "status", "rename"} <= {
        child.name for child in groups["tempvoice"].commands
    }
    assert {"add", "remove", "list", "prefix"} <= {
        child.name for child in groups["customcommand"].commands
    }
    assert {"add", "remove", "list"} <= {child.name for child in groups["autoresponder"].commands}
    ai = groups["ai"]
    assert {
        "channel",
        "model",
        "persona",
        "status",
        "summary",
        "reset",
        "tools",
        "memory",
        "knowledge",
    } <= {child.name for child in ai.commands}


async def test_intents_do_not_require_members_by_default(bot: DiscordBot) -> None:
    assert bot.intents.members is False
    assert bot.intents.message_content is True


async def test_module_migrations_created_tables(bot: DiscordBot) -> None:
    rows = await bot.db.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    tables = {row["name"] for row in rows}
    assert {
        "guild_settings",
        "moderation_warnings",
        "moderation_config",
        "moderation_cases",
        "moderation_lock_state",
        "moderation_lock_snapshots",
        "tags",
        "welcome_config",
        "welcome_leave_config",
        "welcome_boost_config",
        "autoroles",
        "levels",
        "leveling_config",
        "suggestions",
        "suggestion_votes",
        "reminders",
        "reaction_roles",
        "giveaways",
        "giveaway_entries",
        "stats_snapshots",
        "stats_invite_joins",
        "tempvoice_channels",
        "custom_commands",
        "autoresponders",
        "ticket_form_questions",
        "ai_chat_channels",
        "ai_chat_turns",
        "ai_chat_facts",
        "ai_chat_embeddings",
        "ai_chat_summaries",
        "ai_chat_knowledge",
        "ai_chat_reminders",
        "automod_config",
        "automod_exempt_channels",
        "automod_exempt_roles",
    } <= tables


async def test_module_can_be_unloaded_and_reloaded(bot: DiscordBot) -> None:
    await bot.unload_module("tags")
    assert "tags" not in bot.loaded_modules
    assert "tag" not in command_names(bot)

    await bot.load_module(bot.available_modules["tags"])
    assert "tags" in bot.loaded_modules
    assert "tag" in command_names(bot)


async def test_reload_keeps_module_loaded(bot: DiscordBot) -> None:
    await bot.reload_module("meta")
    assert "meta" in bot.loaded_modules
    assert "ping" in command_names(bot)


async def test_unload_unknown_module_raises(bot: DiscordBot) -> None:
    with pytest.raises(ModuleError):
        await bot.unload_module("nope")


async def test_disabled_module_is_not_loaded() -> None:
    settings = Settings(
        DISCORD_TOKEN="test-token",
        SYNC_COMMANDS=False,
        DATABASE_PATH=":memory:",
        DISABLED_MODULES="welcome",
    )
    instance = DiscordBot(settings)
    await instance.setup_hook()
    try:
        assert "welcome" in instance.available_modules
        assert "welcome" not in instance.loaded_modules
        assert "welcome" not in command_names(instance)
    finally:
        await instance.close()
