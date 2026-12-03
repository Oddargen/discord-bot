"""Roles automatically given to new members."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.extras.repository import AutoroleRepository
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class AutoroleCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = AutoroleRepository(bot.db)

    autorole = app_commands.Group(
        name="autorole",
        description="Roles given when a member joins.",
        guild_only=True,
    )

    @autorole.command(name="add", description="Add a role given on join.")
    @app_commands.describe(role="Role to give to new members")
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def add(self, interaction: discord.Interaction, role: discord.Role) -> None:
        guild = interaction.guild
        if guild is None:
            raise UserError("This command can only be used in a server.")
        if guild.me is None or role.position >= guild.me.top_role.position:
            raise UserError("I cannot assign a role at or above my highest role.")
        if not await self.repo.add(guild.id, role.id):
            raise UserError(f"{role.mention} is already an autorole.")
        await interaction.response.send_message(
            embed=embeds.success("Autorole added", f"{role.mention} will be given to new members."),
            ephemeral=True,
        )

    @autorole.command(name="remove", description="Remove an autorole.")
    @app_commands.describe(role="Role to stop giving")
    @app_commands.default_permissions(manage_roles=True)
    @app_commands.checks.has_permissions(manage_roles=True)
    async def remove(self, interaction: discord.Interaction, role: discord.Role) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if not await self.repo.remove(interaction.guild.id, role.id):
            raise UserError(f"{role.mention} is not an autorole.")
        await interaction.response.send_message(
            embed=embeds.success("Autorole removed", f"{role.mention} is no longer given."),
            ephemeral=True,
        )

    @autorole.command(name="list", description="List the autoroles.")
    async def list_roles(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        roles = await self.repo.list(interaction.guild.id)
        text = "\n".join(f"• <@&{role_id}>" for role_id in roles) or "No autorole is configured."
        await interaction.response.send_message(
            embed=embeds.info("Autoroles", text), ephemeral=True
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        for role_id in await self.repo.list(member.guild.id):
            role = member.guild.get_role(role_id)
            if role is None:
                continue
            try:
                await member.add_roles(role, reason="Autorole")
            except discord.HTTPException:
                logger.warning(
                    "Cannot give autorole %s to %s in guild %s",
                    role_id,
                    member.id,
                    member.guild.id,
                    exc_info=True,
                )
