"""Extra server features: autorole, leveling, utility, embeds, suggestions and reminders."""

from __future__ import annotations

from typing import TYPE_CHECKING

from modules.extras.autorole import AutoroleCog
from modules.extras.embed import EmbedCog
from modules.extras.giveaways import GiveawayCog
from modules.extras.leveling import LevelingCog
from modules.extras.migrations import MIGRATIONS
from modules.extras.reactionroles import ReactionRoleCog
from modules.extras.reminders import ReminderCog
from modules.extras.suggestions import SuggestionCog
from modules.extras.utility import UtilityCog
from registry import ModuleMetadata

if TYPE_CHECKING:
    from bot import DiscordBot

MODULE = ModuleMetadata(
    name="extras",
    description="Autorole, leveling, utility commands, embeds, suggestions and reminders",
    requires_database=True,
)

COGS = (
    AutoroleCog,
    LevelingCog,
    UtilityCog,
    EmbedCog,
    SuggestionCog,
    ReminderCog,
    ReactionRoleCog,
    GiveawayCog,
)


async def setup(bot: DiscordBot) -> None:
    await bot.db.migrate(MODULE.name, MIGRATIONS)
    for cog in COGS:
        await bot.add_cog(cog(bot))
