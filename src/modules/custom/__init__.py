"""Custom commands and automatic message responders."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.custom.cog import CustomCog
from modules.custom.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="custom",
    description="Per-server custom commands and autoresponders",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(CustomCog(bot))
