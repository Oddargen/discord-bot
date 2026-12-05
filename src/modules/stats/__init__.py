"""Stats module: server statistics and a member counter channel."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.stats.cog import StatsCog
from modules.stats.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="stats",
    description="Server statistics, growth, invites and a live member counter",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(StatsCog(bot))
