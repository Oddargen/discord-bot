"""User, server and avatar information."""

from __future__ import annotations

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from ui import embeds


class UtilityCog(ModuleCog):
    module_name = "extras"

    utility = app_commands.Group(
        name="utility",
        description="User and server information.",
        guild_only=True,
    )

    @utility.command(name="userinfo", description="Show information about a member.")
    @app_commands.describe(member="Member to inspect (defaults to you)")
    async def userinfo(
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

    @utility.command(name="serverinfo", description="Show information about the server.")
    async def serverinfo(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            raise UserError("This command can only be used in a server.")
        result = embeds.info(guild.name, guild.description)
        if guild.icon is not None:
            result.set_thumbnail(url=guild.icon.url)
        result.add_field(name="ID", value=f"`{guild.id}`", inline=True)
        result.add_field(name="Owner", value=f"<@{guild.owner_id}>", inline=True)
        result.add_field(
            name="Created",
            value=discord.utils.format_dt(guild.created_at, "R"),
            inline=True,
        )
        result.add_field(name="Members", value=str(guild.member_count or 0), inline=True)
        result.add_field(name="Roles", value=str(len(guild.roles)), inline=True)
        result.add_field(name="Channels", value=str(len(guild.channels)), inline=True)
        result.add_field(
            name="Verification",
            value=str(guild.verification_level).title(),
            inline=True,
        )
        result.add_field(
            name="Boosts",
            value=f"{guild.premium_subscription_count or 0} (level {guild.premium_tier})",
            inline=True,
        )
        await interaction.response.send_message(embed=result)

    @utility.command(name="avatar", description="Show a member's avatar.")
    @app_commands.describe(member="Member whose avatar to show (defaults to you)")
    async def avatar(
        self, interaction: discord.Interaction, member: discord.Member | None = None
    ) -> None:
        target = member or interaction.user
        result = embeds.info(f"Avatar — {target}", target.mention)
        result.set_image(url=target.display_avatar.url)
        await interaction.response.send_message(embed=result)
