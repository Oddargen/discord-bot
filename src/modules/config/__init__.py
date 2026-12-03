"""Config module: one guided panel for every server setting."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.config.cog import ConfigCog
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="config",
    description="Guided per-server configuration for the other modules",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(ConfigCog(bot))
