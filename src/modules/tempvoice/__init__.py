"""Temporary voice channels created when a member joins a hub channel."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.tempvoice.cog import TempVoiceCog
from modules.tempvoice.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="tempvoice",
    description="Join-to-create temporary voice channels",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(TempVoiceCog(bot))
