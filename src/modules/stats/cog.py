"""Server statistics, growth history and a live member counter channel."""

from __future__ import annotations

import io
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from cog import ModuleCog
from guild_settings import GuildSettings
from modules.stats.chart import render_growth
from modules.stats.repository import StatsRepository
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class StatsCog(ModuleCog):
    module_name = "stats"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.repo = StatsRepository(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.counter.is_running():
            self.counter.start()
        if not self.snapshot.is_running():
            self.snapshot.start()

    async def cog_unload(self) -> None:
        self.counter.cancel()
        self.snapshot.cancel()

    @tasks.loop(minutes=10)
    async def counter(self) -> None:
        for guild in self.bot.guilds:
            channel_id = await self.settings.get_int(guild.id, "stats_channel_id")
            if channel_id is None:
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.VoiceChannel):
                continue
            name = f"Members: {guild.member_count or 0}"
            if channel.name == name:
                continue
            try:
                await channel.edit(name=name, reason="Member counter")
            except discord.HTTPException:
                logger.debug("Cannot rename stats channel %s", channel.id, exc_info=True)

    @counter.before_loop
    async def before_counter(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(minutes=30)
    async def snapshot(self) -> None:
        await self._record_snapshots()
        await self.repo.prune()

    @snapshot.before_loop
    async def before_snapshot(self) -> None:
        await self.bot.wait_until_ready()

    async def _record_snapshots(self) -> None:
        for guild in self.bot.guilds:
            await self._record_guild(guild)

    async def _record_guild(self, guild: discord.Guild) -> None:
        channels = guild.channels
        try:
            await self.repo.add(
                guild.id,
                members=guild.member_count or 0,
                text_channels=sum(
                    1 for channel in channels if isinstance(channel, discord.TextChannel)
                ),
                voice_channels=sum(
                    1 for channel in channels if isinstance(channel, discord.VoiceChannel)
                ),
                roles=len(guild.roles),
                boosts=guild.premium_subscription_count or 0,
            )
        except Exception:
            logger.warning("Cannot record stats snapshot for guild %s", guild.id, exc_info=True)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self._record_guild(member.guild)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._record_guild(member.guild)

    stats = app_commands.Group(
        name="stats",
        description="Server statistics and information.",
        guild_only=True,
    )

    @stats.command(name="server", description="Show server statistics.")
    async def server(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        channels = guild.channels
        text = sum(1 for channel in channels if isinstance(channel, discord.TextChannel))
        voice = sum(1 for channel in channels if isinstance(channel, discord.VoiceChannel))
        categories = sum(1 for channel in channels if isinstance(channel, discord.CategoryChannel))
        result = embeds.info(f"Statistics — {guild.name}", guild.description)
        if guild.icon is not None:
            result.set_thumbnail(url=guild.icon.url)
        result.add_field(name="Members", value=str(guild.member_count or 0), inline=True)
        result.add_field(
            name="Channels",
            value=f"{text} text · {voice} voice · {categories} categories",
            inline=True,
        )
        result.add_field(name="Roles", value=str(len(guild.roles)), inline=True)
        result.add_field(name="Emojis", value=str(len(guild.emojis)), inline=True)
        boosts = guild.premium_subscription_count or 0
        result.add_field(
            name="Boosts",
            value=f"{boosts} (level {guild.premium_tier})",
            inline=True,
        )
        result.add_field(name="Owner", value=f"<@{guild.owner_id}>", inline=True)
        result.add_field(
            name="Created", value=discord.utils.format_dt(guild.created_at, "R"), inline=True
        )
        counter_id = await self.settings.get_int(guild.id, "stats_channel_id")
        if counter_id is not None:
            counter_channel = guild.get_channel(counter_id)
            if counter_channel is not None:
                result.add_field(name="Counter", value=counter_channel.mention, inline=True)
        result.set_footer(text=f"ID: {guild.id}")
        await interaction.response.send_message(embed=result)

    @stats.command(name="growth", description="Show member growth over time.")
    @app_commands.describe(days="History window in days (7-90)")
    async def growth(
        self,
        interaction: discord.Interaction,
        days: app_commands.Range[int, 7, 90] = 30,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        snapshots = await self.repo.history(guild.id, days)
        if len(snapshots) < 2:
            await interaction.response.send_message(
                embed=embeds.info(
                    "Member growth",
                    f"Only {len(snapshots)} snapshot(s) recorded in the last {days} days. "
                    "The bot records one every 30 minutes and when members join or leave; "
                    "try again after the next change.",
                ),
                ephemeral=True,
            )
            return

        png = render_growth(snapshots, guild.name, days)
        current = snapshots[-1].members
        first = snapshots[0].members
        change = current - first
        peak = max(snapshot.members for snapshot in snapshots)
        result = embeds.info(
            "Member growth",
            f"Last {days} days · {len(snapshots)} snapshots",
        )
        result.add_field(name="Members", value=f"{current:,}", inline=True)
        result.add_field(
            name="Change",
            value=f"{change:+,}",
            inline=True,
        )
        result.add_field(name="Peak", value=f"{peak:,}", inline=True)
        result.set_image(url="attachment://growth.png")
        result.set_footer(text=f"Server ID: {guild.id}")
        await interaction.response.send_message(
            embed=result,
            file=discord.File(io.BytesIO(png), filename="growth.png"),
        )

    @stats.command(name="user", description="Show information about a member.")
    @app_commands.describe(member="Member to inspect (defaults to you)")
    async def user(
        self, interaction: discord.Interaction, member: discord.Member | None = None
    ) -> None:
        target = member or interaction.user
        result = embeds.info(f"User — {target}", target.mention)
        result.set_thumbnail(url=target.display_avatar.url)
        result.add_field(name="ID", value=f"`{target.id}`", inline=True)
        result.add_field(name="Bot", value="yes" if target.bot else "no", inline=True)
        result.add_field(
            name="Created",
            value=discord.utils.format_dt(target.created_at, "R"),
            inline=True,
        )
        if isinstance(target, discord.Member):
            result.add_field(
                name="Joined",
                value=discord.utils.format_dt(target.joined_at, "R")
                if target.joined_at
                else "unknown",
                inline=True,
            )
            result.add_field(name="Top role", value=target.top_role.mention, inline=True)
            result.add_field(name="Roles", value=str(len(target.roles) - 1), inline=True)
        await interaction.response.send_message(embed=result)

    @stats.command(name="channel", description="Show information about a channel.")
    @app_commands.describe(channel="Channel to inspect (defaults to the current one)")
    async def channel(
        self,
        interaction: discord.Interaction,
        channel: discord.abc.GuildChannel | None = None,
    ) -> None:
        target = channel or interaction.channel
        if target is None:
            return
        result = embeds.info(f"Channel — {target.name}", target.mention)
        result.add_field(name="ID", value=f"`{target.id}`", inline=True)
        result.add_field(name="Type", value=str(target.type), inline=True)
        result.add_field(
            name="Category",
            value=target.category.mention if target.category else "none",
            inline=True,
        )
        result.add_field(
            name="Created",
            value=discord.utils.format_dt(target.created_at, "R"),
            inline=True,
        )
        if isinstance(target, discord.TextChannel):
            result.add_field(name="Slowmode", value=f"{target.slowmode_delay}s", inline=True)
            result.add_field(name="NSFW", value="yes" if target.nsfw else "no", inline=True)
            if target.topic:
                result.add_field(name="Topic", value=truncate(target.topic, 1024), inline=False)
        await interaction.response.send_message(embed=result)
