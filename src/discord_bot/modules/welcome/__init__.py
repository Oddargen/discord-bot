"""Welcome module: greet new members."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.welcome.cog import WelcomeCog
from discord_bot.modules.welcome.migrations import MIGRATIONS
from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="welcome",
    description="Welcome messages for new members",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(WelcomeCog(bot))
