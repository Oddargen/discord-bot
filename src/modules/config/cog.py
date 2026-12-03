"""Guided per-server configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from guild_settings import GuildSettings
from modules.config.views import ConfigView

if TYPE_CHECKING:
    from bot import DiscordBot


class ConfigCog(ModuleCog):
    module_name = "config"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @app_commands.command(
        name="config",
        description="Configure the bot for this server (logs, tickets, GitHub, stats).",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def config(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        view = ConfigView(self, interaction.guild)
        await interaction.response.send_message(
            embed=await view.render(), view=view, ephemeral=True
        )
