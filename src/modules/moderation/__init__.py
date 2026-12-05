"""Moderation module: purge, kick, ban, timeout and warnings."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.moderation.cog import ModerationCog
from modules.moderation.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="moderation",
    description="Moderation tools: cases, warnings, channel controls and lockdowns",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(ModerationCog(bot))
