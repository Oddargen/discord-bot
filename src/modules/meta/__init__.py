"""Meta module: ping, uptime, about and help."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.meta.cog import MetaCog
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="meta",
    description="Bot information and help commands",
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(MetaCog(bot))
