"""Server statistics and a live member counter channel."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from cog import ModuleCog
from guild_settings import GuildSettings
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class StatsCog(ModuleCog):
    module_name = "stats"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.counter.is_running():
            self.counter.start()

    async def cog_unload(self) -> None:
        self.counter.cancel()

    @tasks.loop(minutes=10)
    async def counter(self) -> None:
        for guild in self.bot.guilds:
            channel_id = await self.settings.get_int(guild.id, "stats_channel_id")
            if channel_id is None:
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.VoiceChannel):
                continue
            name = f"Membres : {guild.member_count or 0}"
            if channel.name == name:
                continue
            try:
                await channel.edit(name=name, reason="Compteur de membres")
            except discord.HTTPException:
                logger.debug("Cannot rename stats channel %s", channel.id, exc_info=True)

    @counter.before_loop
    async def before_counter(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(name="stats", description="Affiche les statistiques du serveur.")
    @app_commands.guild_only()
    async def stats(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        channels = guild.channels
        text = sum(1 for channel in channels if isinstance(channel, discord.TextChannel))
        voice = sum(1 for channel in channels if isinstance(channel, discord.VoiceChannel))
        categories = sum(1 for channel in channels if isinstance(channel, discord.CategoryChannel))
        result = embeds.info(f"Statistiques — {guild.name}", guild.description)
        if guild.icon is not None:
            result.set_thumbnail(url=guild.icon.url)
        result.add_field(name="Membres", value=str(guild.member_count or 0), inline=True)
        result.add_field(
            name="Salons",
            value=f"{text} texte · {voice} vocal · {categories} catégories",
            inline=True,
        )
        result.add_field(name="Rôles", value=str(len(guild.roles)), inline=True)
        result.add_field(name="Émojis", value=str(len(guild.emojis)), inline=True)
        boosts = guild.premium_subscription_count or 0
        result.add_field(
            name="Boosts",
            value=f"{boosts} (niveau {guild.premium_tier})",
            inline=True,
        )
        result.add_field(name="Propriétaire", value=f"<@{guild.owner_id}>", inline=True)
        result.add_field(
            name="Créé", value=discord.utils.format_dt(guild.created_at, "R"), inline=True
        )
        counter_id = await self.settings.get_int(guild.id, "stats_channel_id")
        if counter_id is not None:
            counter_channel = guild.get_channel(counter_id)
            if counter_channel is not None:
                result.add_field(name="Compteur", value=counter_channel.mention, inline=True)
        result.set_footer(text=f"ID : {guild.id}")
        await interaction.response.send_message(embed=result)
