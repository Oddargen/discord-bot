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

    config = app_commands.Group(
        name="config",
        description="Configure the bot for this server.",
        guild_only=True,
    )

    async def _open(self, interaction: discord.Interaction, section: str) -> None:
        if interaction.guild is None:
            return
        view = ConfigView(self, interaction.guild, section=section)
        await interaction.response.send_message(
            embed=await view.render(), view=view, ephemeral=True
        )

    @config.command(name="show", description="Open the configuration panel.")
    @app_commands.default_permissions(manage_guild=True)
    async def show(self, interaction: discord.Interaction) -> None:
        await self._open(interaction, "logs")

    @config.command(name="logs", description="Configure the activity log.")
    @app_commands.default_permissions(manage_guild=True)
    async def logs(self, interaction: discord.Interaction) -> None:
        await self._open(interaction, "logs")

    @config.command(name="tickets", description="Configure the ticket system.")
    @app_commands.default_permissions(manage_guild=True)
    async def tickets(self, interaction: discord.Interaction) -> None:
        await self._open(interaction, "tickets")

    @config.command(name="github", description="Configure the GitHub feed.")
    @app_commands.default_permissions(manage_guild=True)
    async def github(self, interaction: discord.Interaction) -> None:
        await self._open(interaction, "github")

    @config.command(name="stats", description="Configure the stats counter.")
    @app_commands.default_permissions(manage_guild=True)
    async def stats(self, interaction: discord.Interaction) -> None:
        await self._open(interaction, "stats")
