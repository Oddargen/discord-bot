"""Meta module: ping, uptime, about and help."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.meta.cog import MetaCog
from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="meta",
    description="Bot information and help commands",
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(MetaCog(bot))
