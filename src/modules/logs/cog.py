"""Private activity log fed by Discord gateway events."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord.ext import commands

from cog import ModuleCog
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
            "Message supprimé",
            truncate(message.content or "*aucun texte*", 1024),
            embeds.COLOR_ERROR,
        )
        result.add_field(name="Auteur", value=f"{message.author} (`{message.author.id}`)")
        result.add_field(name="Salon", value=message.channel.mention)
        if message.attachments:
            result.add_field(name="Pièces jointes", value=str(len(message.attachments)))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot or before.content == after.content:
            return
        channel = await self._channel(after.guild)
        if channel is None or after.channel.id == channel.id:
            return
        result = self._embed(
            "Message modifié", f"[Aller au message]({after.jump_url})", embeds.COLOR_WARNING
        )
        result.add_field(
            name="Avant", value=truncate(before.content or "*vide*", 1024), inline=False
        )
        result.add_field(
            name="Après", value=truncate(after.content or "*vide*", 1024), inline=False
        )
        result.add_field(name="Auteur", value=f"{after.author} (`{after.author.id}`)")
        result.add_field(name="Salon", value=after.channel.mention)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed(
            "Membre rejoint", f"{member.mention} (`{member.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(name="Compte créé", value=discord.utils.format_dt(member.created_at, "R"))
        result.add_field(name="Membres", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed(
            "Membre parti", f"{member} (`{member.id}`)", embeds.COLOR_WARNING
        )
        if member.joined_at is not None:
            result.add_field(
                name="Avait rejoint", value=discord.utils.format_dt(member.joined_at, "R")
            )
        result.add_field(name="Membres", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Membre banni", f"{user} (`{user.id}`)", embeds.COLOR_ERROR)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Membre débanni", f"{user} (`{user.id}`)", embeds.COLOR_SUCCESS)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Salon créé", f"{channel.mention} (`{channel.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(name="Type", value=str(channel.type))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Salon supprimé", f"`{channel.name}` (`{channel.id}`)", embeds.COLOR_ERROR
        )
        result.add_field(name="Type", value=str(channel.type))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed(
            "Rôle créé", f"{role.mention} (`{role.id}`)", embeds.COLOR_SUCCESS
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed(
            "Rôle supprimé", f"`{role.name}` (`{role.id}`)", embeds.COLOR_ERROR
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Nom : `{before.name}` → `{after.name}`")
        if before.color != after.color:
            changes.append(f"Couleur : `{before.color}` → `{after.color}`")
        if before.hoist != after.hoist:
            changes.append(f"Affiché séparément : `{before.hoist}` → `{after.hoist}`")
        if before.mentionable != after.mentionable:
            changes.append(f"Mentionnable : `{before.mentionable}` → `{after.mentionable}`")
        if not changes:
            return
        result = self._embed(
            "Rôle modifié", f"{after.mention} (`{after.id}`)", embeds.COLOR_WARNING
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
            description = f"{member.mention} a rejoint {after.channel.mention}"
            color = embeds.COLOR_SUCCESS
        elif before.channel is not None and after.channel is None:
            description = f"{member.mention} a quitté {before.channel.mention}"
            color = embeds.COLOR_WARNING
        else:
            description = (
                f"{member.mention} : {before.channel.mention} → {after.channel.mention}"
            )
            color = embeds.COLOR_INFO
        await self._send(channel, self._embed("Vocal", description, color))
