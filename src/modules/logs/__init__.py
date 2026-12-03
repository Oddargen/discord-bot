"""Logs module: private activity log for the server."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.logs.cog import LogsCog
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="logs",
    description="Private activity log for messages, members and channels",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(LogsCog(bot))
