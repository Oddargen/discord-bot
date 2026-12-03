"""Reaction roles: add or remove a role from a reaction."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.extras.repository import ReactionRoleRepository
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class ReactionRoleCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = ReactionRoleRepository(bot.db)

    reactionrole = app_commands.Group(
        name="reactionrole",
        description="Roles given from reactions.",
        guild_only=True,
    )

    @reactionrole.command(name="create", description="Bind an emoji on a message to a role.")
    @app_commands.describe(
        channel="Channel containing the message",
        message_id="ID of the message",
        emoji="Emoji members react with",
        role="Role to give",
    )
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def create(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message_id: int,
        emoji: str,
        role: discord.Role,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            raise UserError("This command can only be used in a server.")
        if guild.me is None or role.position >= guild.me.top_role.position:
            raise UserError("I cannot assign a role at or above my highest role.")
        await interaction.response.defer(ephemeral=True)
        try:
            message = await channel.fetch_message(message_id)
        except discord.NotFound as exc:
            raise UserError("No message with that ID in that channel.") from exc
        except discord.HTTPException as exc:
            raise UserError("Could not fetch that message.") from exc
        try:
            partial = discord.PartialEmoji.from_str(emoji)
        except (ValueError, TypeError) as exc:
            raise UserError("Invalid emoji.") from exc
        try:
            await message.add_reaction(partial)
        except discord.HTTPException as exc:
            raise UserError("Could not add the reaction to that message.") from exc
        await self.repo.add(guild.id, message.id, channel.id, str(partial), role.id)
        await interaction.followup.send(
            embed=embeds.success(
                "Reaction role added",
                f"{partial} on [this message]({message.jump_url}) gives {role.mention}.",
            ),
            ephemeral=True,
        )

    @reactionrole.command(name="remove", description="Remove a reaction role.")
    @app_commands.describe(message_id="ID of the message", emoji="Emoji to unbind")
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def remove(
        self,
        interaction: discord.Interaction,
        message_id: int,
        emoji: str,
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        try:
            partial = discord.PartialEmoji.from_str(emoji)
        except (ValueError, TypeError) as exc:
            raise UserError("Invalid emoji.") from exc
        if not await self.repo.remove(interaction.guild_id, message_id, str(partial)):
            raise UserError("No reaction role is bound to that emoji on that message.")
        await interaction.response.send_message(
            embed=embeds.success("Reaction role removed", "The binding was deleted."),
            ephemeral=True,
        )

    @reactionrole.command(name="list", description="List the reaction roles.")
    async def list_roles(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        mappings = await self.repo.list(interaction.guild_id)
        text = (
            "\n".join(
                f"• {mapping['emoji']} → <@&{mapping['role_id']}> "
                f"in <#{mapping['channel_id']}> (message `{mapping['message_id']}`)"
                for mapping in mappings
            )
            or "No reaction role is configured."
        )
        await interaction.response.send_message(
            embed=embeds.info("Reaction roles", text), ephemeral=True
        )

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id is None or self.bot.user is None or payload.user_id == self.bot.user.id:
            return
        await self._toggle(payload, add=True)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        if payload.guild_id is None or self.bot.user is None or payload.user_id == self.bot.user.id:
            return
        await self._toggle(payload, add=False)

    async def _toggle(self, payload: discord.RawReactionActionEvent, *, add: bool) -> None:
        if payload.guild_id is None:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        mapping = await self.repo.get(payload.guild_id, payload.message_id, str(payload.emoji))
        if mapping is None:
            return
        member = guild.get_member(payload.user_id)
        role = guild.get_role(int(mapping["role_id"]))
        if member is None or role is None:
            return
        try:
            if add:
                await member.add_roles(role, reason="Reaction role")
            else:
                await member.remove_roles(role, reason="Reaction role")
        except discord.HTTPException:
            logger.warning(
                "Cannot toggle reaction role %s for %s",
                role.id,
                member.id,
                exc_info=True,
            )
