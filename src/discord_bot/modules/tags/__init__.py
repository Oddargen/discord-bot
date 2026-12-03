"""Tags module: per-server reusable snippets."""

from __future__ import annotations

from typing import TYPE_CHECKING

from discord_bot.modules.tags.cog import TagsCog
from discord_bot.modules.tags.migrations import MIGRATIONS
from discord_bot.registry import ModuleMetadata

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

MODULE = ModuleMetadata(
    name="tags",
    description="Per-server reusable snippets",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(TagsCog(bot))
