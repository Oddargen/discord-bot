"""Pollinations AI chat with persistent memory and tools."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.ai_chat.cog import AIChatCog
from modules.ai_chat.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="ai_chat",
    description="Pollinations AI chat with memory and tools",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(AIChatCog(bot))
