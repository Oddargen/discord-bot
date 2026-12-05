"""Join-to-create temporary voice channels."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.tempvoice.repository import TempVoiceRepository
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class TempVoiceCog(ModuleCog):
    module_name = "tempvoice"
    tempvoice = app_commands.Group(
        name="tempvoice",
        description="Temporary voice channels.",
        guild_only=True,
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.repo = TempVoiceRepository(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @tempvoice.command(name="setup", description="Configure the join-to-create hub.")
    @app_commands.describe(
        hub="Voice channel members join to create their own channel",
        category="Category for the temporary channels (defaults to the hub category)",
        name="Channel name template; {user}, {display} and {guild} are available",
        limit="Optional user limit (0 means unlimited)",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def setup(
        self,
        interaction: discord.Interaction,
        hub: discord.VoiceChannel,
        category: discord.CategoryChannel | None = None,
        name: str = "{user}'s channel",
        limit: app_commands.Range[int, 0, 99] = 0,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        if hub.guild.id != guild.id or (category is not None and category.guild.id != guild.id):
            raise UserError("The hub and category must belong to this server.")
        name = name.strip()
        if not name or len(name) > 100:
            raise UserError("The channel name template must be between 1 and 100 characters.")
        await self.settings.set(guild.id, "tempvoice_hub_id", hub.id)
        await self.settings.set(
            guild.id,
            "tempvoice_category_id",
            category.id if category is not None else (hub.category.id if hub.category else None),
        )
        await self.settings.set(guild.id, "tempvoice_name", name)
        await self.settings.set(guild.id, "tempvoice_limit", limit)
        await interaction.response.send_message(
            embed=embeds.success(
                "Temporary voice channels enabled",
                f"Hub: {hub.mention}\n"
                f"Category: {category.mention if category else 'hub category'}\n"
                f"Name: `{name}`\nLimit: `{limit or 'unlimited'}`",
            ),
            ephemeral=True,
        )

    @tempvoice.command(name="disable", description="Disable join-to-create channels.")
    @app_commands.default_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        for key in (
            "tempvoice_hub_id",
            "tempvoice_category_id",
            "tempvoice_name",
            "tempvoice_limit",
        ):
            await self.settings.set(guild.id, key, None)
        await interaction.response.send_message(
            embed=embeds.success("Temporary voice channels disabled."),
            ephemeral=True,
        )

    @tempvoice.command(name="status", description="Show the temporary voice configuration.")
    async def status(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        hub_id = await self.settings.get_int(guild.id, "tempvoice_hub_id")
        category_id = await self.settings.get_int(guild.id, "tempvoice_category_id")
        name = await self.settings.get(guild.id, "tempvoice_name", "{user}'s channel")
        limit = await self.settings.get_int(guild.id, "tempvoice_limit", 0) or 0
        hub = guild.get_channel(hub_id) if hub_id is not None else None
        category = guild.get_channel(category_id) if category_id is not None else None
        result = embeds.info("Temporary voice channels")
        result.add_field(name="Hub", value=hub.mention if hub else "not configured")
        result.add_field(name="Category", value=category.mention if category else "hub category")
        result.add_field(name="Name template", value=f"`{name}`")
        result.add_field(name="Limit", value=str(limit or "unlimited"))
        result.add_field(name="Active channels", value=str(await self.repo.count(guild.id)))
        await interaction.response.send_message(embed=result, ephemeral=True)

    @tempvoice.command(name="rename", description="Rename your temporary voice channel.")
    @app_commands.describe(name="New channel name")
    async def rename(self, interaction: discord.Interaction, name: str) -> None:
        channel = interaction.channel
        if not isinstance(channel, discord.VoiceChannel):
            raise UserError("Use this command in your temporary voice channel.")
        record = await self.repo.get(channel.id)
        if record is None:
            raise UserError("This is not a temporary voice channel.")
        if (
            record.owner_id != interaction.user.id
            and not interaction.user.guild_permissions.manage_channels
        ):
            raise UserError("Only the channel owner can rename it.")
        name = name.strip()
        if not name or len(name) > 100:
            raise UserError("The channel name must be between 1 and 100 characters.")
        await channel.edit(name=name, reason=f"Temporary voice renamed by {interaction.user}")
        await interaction.response.send_message(f"Channel renamed to **{name}**.", ephemeral=True)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if member.bot or member.guild is None:
            return
        hub_id = await self.settings.get_int(member.guild.id, "tempvoice_hub_id")
        if hub_id is None:
            return
        if after.channel is not None and after.channel.id == hub_id:
            await self._create_for(member, after.channel)
        elif before.channel is not None and before.channel != after.channel:
            await self._cleanup(before.channel)

    async def _create_for(self, member: discord.Member, hub: discord.VoiceChannel) -> None:
        guild = member.guild
        existing = await self.repo.get_by_owner(guild.id, member.id)
        if existing is not None:
            channel = guild.get_channel(existing.channel_id)
            if isinstance(channel, discord.VoiceChannel):
                try:
                    await member.move_to(channel, reason="Returning to temporary channel")
                    logger.info(
                        "Moved member %s back to temporary channel %s in guild %s",
                        member.id,
                        channel.id,
                        guild.id,
                    )
                except discord.HTTPException:
                    logger.debug("Cannot move %s to their temp channel", member.id, exc_info=True)
                return
            await self.repo.delete(existing.channel_id)

        category_id = await self.settings.get_int(guild.id, "tempvoice_category_id")
        category = guild.get_channel(category_id) if category_id is not None else None
        if not isinstance(category, discord.CategoryChannel):
            category = hub.category
        template = await self.settings.get(guild.id, "tempvoice_name", "{user}'s channel")
        limit = await self.settings.get_int(guild.id, "tempvoice_limit", 0) or 0
        name = self._channel_name(template or "{user}'s channel", member)
        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=True, connect=True),
            member: discord.PermissionOverwrite(
                manage_channels=True,
                move_members=True,
                mute_members=True,
                deafen_members=True,
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                manage_channels=True,
                move_members=True,
            ),
        }
        try:
            channel = await guild.create_voice_channel(
                name=name,
                category=category,
                overwrites=overwrites,
                user_limit=limit,
                reason=f"Temporary voice channel for {member}",
            )
        except discord.HTTPException:
            logger.warning(
                "Cannot create temporary voice channel guild=%s member=%s hub=%s",
                guild.id,
                member.id,
                hub.id,
                exc_info=True,
            )
            return
        try:
            await member.move_to(channel, reason="Joined the temporary voice hub")
            await self.repo.create(channel.id, guild.id, member.id)
            logger.info(
                "Created temporary voice channel guild=%s channel=%s member=%s",
                guild.id,
                channel.id,
                member.id,
            )
        except discord.HTTPException:
            logger.warning(
                "Cannot move %s to their temporary channel %s", member.id, channel.id, exc_info=True
            )
            with contextlib.suppress(discord.HTTPException):
                await channel.delete(reason="Temporary channel setup failed")

    async def _cleanup(self, channel: discord.abc.GuildChannel) -> None:
        record = await self.repo.get(channel.id)
        if record is None:
            return
        await asyncio.sleep(1)
        guild = channel.guild
        current = guild.get_channel(channel.id)
        if not isinstance(current, discord.VoiceChannel):
            await self.repo.delete(channel.id)
            return
        if current.members:
            return
        try:
            await current.delete(reason="Empty temporary voice channel")
            logger.info(
                "Deleted empty temporary voice channel %s in guild %s", channel.id, guild.id
            )
        except discord.HTTPException:
            logger.debug("Cannot delete temporary channel %s", channel.id, exc_info=True)
        finally:
            await self.repo.delete(channel.id)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.repo.delete(channel.id)

    @staticmethod
    def _channel_name(template: str, member: discord.Member) -> str:
        name = (
            template.replace("{user}", member.name)
            .replace("{display}", member.display_name)
            .replace("{guild}", member.guild.name)
        )
        return name.strip()[:100] or f"{member.name}'s channel"
