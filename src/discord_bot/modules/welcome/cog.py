"""Welcome messages for new members."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from discord_bot.cog import ModuleCog
from discord_bot.errors import UserError
from discord_bot.modules.welcome.repository import WelcomeRepository
from discord_bot.ui import embeds
from discord_bot.utils.text import render_template

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE = "Welcome {member} to **{guild}**! We are now **{count}** members."
PLACEHOLDERS = "`{member}`, `{user}`, `{guild}`, `{count}`"


class WelcomeCog(ModuleCog):
    """Welcome messages."""

    module_name = "welcome"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = WelcomeRepository(bot.db)
        if not bot.intents.members:
            logger.warning(
                "Server Members intent is disabled: join welcome messages will not be sent. "
                "Enable it in the Discord developer portal and set DISCORD_MEMBERS_INTENT=true."
            )

    welcome = app_commands.Group(
        name="welcome", description="Configures welcome messages.", guild_only=True
    )

    @welcome.command(name="set", description="Sets the welcome channel and message.")
    @app_commands.describe(
        channel="Channel where the message is sent",
        message=f"Welcome message. Variables: {PLACEHOLDERS}",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str | None = None,
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")

        text = message or DEFAULT_MESSAGE
        if len(text) > 1500:
            raise UserError("The welcome message cannot exceed 1500 characters.")
        await self.repo.set(interaction.guild_id, channel.id, text)

        preview = render_template(
            text,
            member=interaction.user.mention,
            user=interaction.user.name,
            guild=interaction.guild.name if interaction.guild else "",
            count=(interaction.guild.member_count or 0) if interaction.guild else 0,
        )
        await interaction.response.send_message(
            embed=embeds.success(
                "Welcome configured",
                f"Channel: {channel.mention}\n\n**Preview:**\n{preview}",
            ),
            ephemeral=True,
        )

    @welcome.command(name="disable", description="Disables welcome messages.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        if not await self.repo.disable(interaction.guild_id):
            raise UserError("No welcome message is configured.")
        await interaction.response.send_message(
            embed=embeds.success("Welcome disabled", "No message will be sent."),
            ephemeral=True,
        )

    @welcome.command(name="show", description="Shows the current configuration.")
    async def show(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get(interaction.guild_id)
        if config is None:
            raise UserError("No welcome message is configured.")

        state = "enabled" if config.enabled else "disabled"
        await interaction.response.send_message(
            embed=embeds.info(
                f"Welcome {state}",
                f"Channel: <#{config.channel_id}>\n\n**Message:**\n{config.message}",
            ),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        config = await self.repo.get(member.guild.id)
        if config is None or not config.enabled:
            return

        channel = member.guild.get_channel(config.channel_id)
        if not isinstance(channel, discord.TextChannel):
            logger.warning("Welcome channel %s is missing or not textual", config.channel_id)
            return

        message = render_template(
            config.message,
            member=member.mention,
            user=member.name,
            guild=member.guild.name,
            count=member.guild.member_count or 0,
        )
        try:
            await channel.send(message, allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            logger.warning("Could not send welcome message in guild %s", member.guild.id)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(WelcomeCog(bot))
