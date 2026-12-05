"""Private activity log fed by Discord gateway events."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class LogsCog(ModuleCog):
    module_name = "logs"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    logs = app_commands.Group(
        name="logs",
        description="Configure the activity log.",
        guild_only=True,
    )

    @logs.command(name="channel", description="Set the activity log channel.")
    @app_commands.default_permissions(manage_guild=True)
    async def set_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "log_channel_id", channel.id)
        await interaction.response.send_message(
            embed=embeds.success(
                "Log channel set", f"Activity will be logged in {channel.mention}."
            ),
            ephemeral=True,
        )

    @logs.command(name="disable", description="Disable the activity log.")
    @app_commands.default_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "log_channel_id", None)
        await interaction.response.send_message(
            embed=embeds.success("Activity log disabled"), ephemeral=True
        )

    @logs.command(name="status", description="Show the activity log status.")
    async def status(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None or interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        channel = await self._channel(interaction.guild)
        text = (
            "No activity log channel is configured."
            if channel is None
            else f"Activity is logged in {channel.mention}."
        )
        await interaction.response.send_message(
            embed=embeds.info("Activity log", text), ephemeral=True
        )

    async def _channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel_id = await self.settings.get_int(guild.id, "log_channel_id")
        if channel_id is None:
            return None
        channel = guild.get_channel(channel_id)
        return channel if isinstance(channel, discord.TextChannel) else None

    async def _send(self, channel: discord.TextChannel, embed: discord.Embed) -> None:
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            logger.warning("Cannot write to log channel %s", channel.id, exc_info=True)

    @staticmethod
    def _embed(
        title: str, description: str | None = None, color: int = embeds.COLOR_INFO
    ) -> discord.Embed:
        result = embeds.embed(title=title, description=description, color=color)
        result.timestamp = discord.utils.utcnow()
        return result

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        channel = await self._channel(message.guild)
        if channel is None or message.channel.id == channel.id:
            return
        result = self._embed(
            "Message deleted",
            truncate(message.content or "*no text*", 1024),
            embeds.COLOR_ERROR,
        )
        result.add_field(name="Author", value=f"{message.author} (`{message.author.id}`)")
        result.add_field(name="Channel", value=message.channel.mention)
        if message.attachments:
            result.add_field(name="Attachments", value=str(len(message.attachments)))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        channel = await self._channel(after.guild)
        if channel is None or after.channel.id == channel.id:
            return
        result = self._embed(
            "Message edited", f"[Jump to message]({after.jump_url})", embeds.COLOR_WARNING
        )
        result.add_field(
            name="Before", value=truncate(before.content or "*empty*", 1024), inline=False
        )
        result.add_field(
            name="After", value=truncate(after.content or "*empty*", 1024), inline=False
        )
        result.add_field(name="Author", value=f"{after.author} (`{after.author.id}`)")
        result.add_field(name="Channel", value=after.channel.mention)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed(
            "Member joined", f"{member.mention} (`{member.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(
            name="Account created", value=discord.utils.format_dt(member.created_at, "R")
        )
        result.add_field(name="Members", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed("Member left", f"{member} (`{member.id}`)", embeds.COLOR_WARNING)
        if member.joined_at is not None:
            result.add_field(name="Joined", value=discord.utils.format_dt(member.joined_at, "R"))
        result.add_field(name="Members", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Member banned", f"{user} (`{user.id}`)", embeds.COLOR_ERROR)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Member unbanned", f"{user} (`{user.id}`)", embeds.COLOR_SUCCESS)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Channel created", f"{channel.mention} (`{channel.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(name="Type", value=str(channel.type))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Channel deleted", f"`{channel.name}` (`{channel.id}`)", embeds.COLOR_ERROR
        )
        result.add_field(name="Type", value=str(channel.type))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if not messages or messages[0].guild is None:
            return
        channel = await self._channel(messages[0].guild)
        if channel is None or messages[0].channel.id == channel.id:
            return
        result = self._embed(
            "Messages bulk deleted",
            f"**{len(messages)}** message(s) in {messages[0].channel.mention}",
            embeds.COLOR_ERROR,
        )
        result.add_field(
            name="Authors",
            value=", ".join(
                sorted({f"{message.author} (`{message.author.id}`)" for message in messages})
            )[:1024],
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        channel = await self._channel(after.guild)
        if channel is None or after.id == channel.id:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if getattr(before, "topic", None) != getattr(after, "topic", None):
            changes.append("Topic changed")
        if getattr(before, "nsfw", None) != getattr(after, "nsfw", None):
            changes.append(
                f"NSFW: `{getattr(before, 'nsfw', None)}` → `{getattr(after, 'nsfw', None)}`"
            )
        if getattr(before, "slowmode_delay", None) != getattr(after, "slowmode_delay", None):
            changes.append(
                f"Slowmode: `{getattr(before, 'slowmode_delay', 0)}s` → "
                f"`{getattr(after, 'slowmode_delay', 0)}s`"
            )
        if getattr(before, "category_id", None) != getattr(after, "category_id", None):
            changes.append("Category changed")
        if before.overwrites != after.overwrites:
            changes.append("Permission overwrites changed")
        if not changes:
            return
        result = self._embed(
            "Channel updated",
            f"{after.mention} (`{after.id}`)\n" + "\n".join(changes),
            embeds.COLOR_WARNING,
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread) -> None:
        channel = await self._channel(thread.guild)
        if channel is None:
            return
        parent = thread.parent.mention if thread.parent else "?"
        result = self._embed(
            "Thread created",
            f"{thread.mention} (`{thread.id}`) in {parent}",
            embeds.COLOR_SUCCESS,
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread) -> None:
        channel = await self._channel(thread.guild)
        if channel is None:
            return
        result = self._embed(
            "Thread deleted", f"`{thread.name}` (`{thread.id}`)", embeds.COLOR_ERROR
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.archived != after.archived:
            changes.append(f"Archived: `{before.archived}` → `{after.archived}`")
        if before.locked != after.locked:
            changes.append(f"Locked: `{before.locked}` → `{after.locked}`")
        if not changes:
            return
        await self._send(
            channel,
            self._embed(
                "Thread updated", f"{after.mention}\n" + "\n".join(changes), embeds.COLOR_WARNING
            ),
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed("Role created", f"{role.mention} (`{role.id}`)", embeds.COLOR_SUCCESS)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed("Role deleted", f"`{role.name}` (`{role.id}`)", embeds.COLOR_ERROR)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.color != after.color:
            changes.append(f"Color: `{before.color}` → `{after.color}`")
        if before.hoist != after.hoist:
            changes.append(f"Hoisted: `{before.hoist}` → `{after.hoist}`")
        if before.mentionable != after.mentionable:
            changes.append(f"Mentionable: `{before.mentionable}` → `{after.mentionable}`")
        if not changes:
            return
        result = self._embed(
            "Role updated", f"{after.mention} (`{after.id}`)", embeds.COLOR_WARNING
        )
        result.description = "\n".join(changes)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if before.channel == after.channel:
            return
        channel = await self._channel(member.guild)
        if channel is None:
            return
        if before.channel is None and after.channel is not None:
            description = f"{member.mention} joined {after.channel.mention}"
            color = embeds.COLOR_SUCCESS
        elif before.channel is not None and after.channel is None:
            description = f"{member.mention} left {before.channel.mention}"
            color = embeds.COLOR_WARNING
        else:
            description = f"{member.mention}: {before.channel.mention} → {after.channel.mention}"
            color = embeds.COLOR_INFO
        await self._send(channel, self._embed("Voice", description, color))
