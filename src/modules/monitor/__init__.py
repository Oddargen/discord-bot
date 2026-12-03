"""Monitor module: live SillyDev resource dashboard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.monitor.cog import MonitorCog
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="monitor",
    description="Live resource dashboard fed by the SillyDev console websocket",
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(MonitorCog(bot))
