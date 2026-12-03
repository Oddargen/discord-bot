"""Admin module: list, load, unload, reload modules and sync commands."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.admin.cog import AdminCog
from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="admin",
    description="Runtime module management and command synchronisation",
)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(AdminCog(bot))
