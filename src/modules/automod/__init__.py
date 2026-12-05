"""Automod and anti-raid protections."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.automod.cog import AutomodCog
from modules.automod.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="automod",
    description="Anti-spam, anti-invite, anti-link, mention and raid protection",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(AutomodCog(bot))
