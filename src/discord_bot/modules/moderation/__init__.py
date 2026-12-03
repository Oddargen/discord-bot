"""Moderation module: purge, kick, ban, timeout and warnings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.moderation.cog import ModerationCog
from discord_bot.modules.moderation.migrations import MIGRATIONS
from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="moderation",
    description="Moderation tools: purge, kick, ban, timeout and warnings",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(ModerationCog(bot))
