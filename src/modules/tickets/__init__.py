"""Tickets module: panel, private channels and transcripts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.tickets.cog import TicketsCog
from modules.tickets.migrations import MIGRATIONS
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="tickets",
    description="Private support tickets with claims and transcripts",
    requires_database=True,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    await bot.add_cog(TicketsCog(bot))
