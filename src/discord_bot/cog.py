"""Base cog giving every module cog the same small contract."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from discord.ext import commands

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot


class ModuleCog(commands.Cog):
    """Base class for module cogs.

    ``module_name`` links a cog back to its module metadata, which the help
    command uses to group commands by module.
    """

    module_name: ClassVar[str] = ""

    def __init__(self, bot: DiscordBot) -> None:
        self.bot = bot
