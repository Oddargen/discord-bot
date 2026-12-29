"""GitHub module: releases, issues, comments and commits feed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.github.cog import GitHubCog
from modules.github.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="github",
    description="GitHub repository feed: releases, issues, comments, pull requests and commits",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(GitHubCog(bot))
