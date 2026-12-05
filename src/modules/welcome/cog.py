"""Welcome messages for new members."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.welcome.repository import WelcomeRepository
from ui import embeds
from utils.text import render_template

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE = "Welcome {member} to **{guild}**! We are now **{count}** members."
DEFAULT_LEAVE_MESSAGE = "{member} left **{guild}**. We are now **{count}** members."
DEFAULT_BOOST_MESSAGE = "Thanks {member} for boosting **{guild}**!"
PLACEHOLDERS = "`{member}`, `{user}`, `{guild}`, `{count}`"


class WelcomeCog(ModuleCog):
    """Welcome messages."""

    module_name = "welcome"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = WelcomeRepository(bot.db)
        if not bot.intents.members:
            logger.warning(
                "Server Members intent is disabled in the Discord developer portal: "
                "join welcome messages will not be sent."
            )

    welcome = app_commands.Group(
        name="welcome", description="Configures welcome messages.", guild_only=True
    )
    leave = app_commands.Group(
        name="leave", description="Configures leave messages.", parent=welcome
    )
    boost = app_commands.Group(
        name="boost", description="Configures boost messages.", parent=welcome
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

    @leave.command(name="set", description="Sets the leave channel and message.")
    @app_commands.describe(
        channel="Channel where the message is sent",
        message=f"Leave message. Variables: {PLACEHOLDERS}",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def leave_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str | None = None,
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        text = message or DEFAULT_LEAVE_MESSAGE
        if len(text) > 1500:
            raise UserError("The leave message cannot exceed 1500 characters.")
        await self.repo.set_leave(interaction.guild_id, channel.id, text)
        await interaction.response.send_message(
            embed=embeds.success(
                "Leave configured",
                f"Channel: {channel.mention}\n\n**Preview:**\n" + self._render(text, interaction),
            ),
            ephemeral=True,
        )

    @leave.command(name="disable", description="Disables leave messages.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def leave_disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        if not await self.repo.disable_leave(interaction.guild_id):
            raise UserError("No leave message is configured.")
        await interaction.response.send_message(
            embed=embeds.success("Leave disabled", "No leave message will be sent."),
            ephemeral=True,
        )

    @leave.command(name="show", description="Shows the leave configuration.")
    async def leave_show(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get_leave(interaction.guild_id)
        if config is None:
            raise UserError("No leave message is configured.")
        await interaction.response.send_message(
            embed=embeds.info(
                f"Leave {'enabled' if config.enabled else 'disabled'}",
                f"Channel: <#{config.channel_id}>\n\n**Message:**\n{config.message}",
            ),
            ephemeral=True,
        )

    @boost.command(name="set", description="Sets the boost channel and message.")
    @app_commands.describe(
        channel="Channel where the message is sent",
        message=f"Boost message. Variables: {PLACEHOLDERS}",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def boost_set(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        message: str | None = None,
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        text = message or DEFAULT_BOOST_MESSAGE
        if len(text) > 1500:
            raise UserError("The boost message cannot exceed 1500 characters.")
        await self.repo.set_boost(interaction.guild_id, channel.id, text)
        await interaction.response.send_message(
            embed=embeds.success(
                "Boost configured",
                f"Channel: {channel.mention}\n\n**Preview:**\n" + self._render(text, interaction),
            ),
            ephemeral=True,
        )

    @boost.command(name="disable", description="Disables boost messages.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def boost_disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        if not await self.repo.disable_boost(interaction.guild_id):
            raise UserError("No boost message is configured.")
        await interaction.response.send_message(
            embed=embeds.success("Boost disabled", "No boost message will be sent."),
            ephemeral=True,
        )

    @boost.command(name="show", description="Shows the boost configuration.")
    async def boost_show(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get_boost(interaction.guild_id)
        if config is None:
            raise UserError("No boost message is configured.")
        await interaction.response.send_message(
            embed=embeds.info(
                f"Boost {'enabled' if config.enabled else 'disabled'}",
                f"Channel: <#{config.channel_id}>\n\n**Message:**\n{config.message}",
            ),
            ephemeral=True,
        )

    @staticmethod
    def _render(message: str, interaction: discord.Interaction) -> str:
        return render_template(
            message,
            member=interaction.user.mention,
            user=interaction.user.name,
            guild=interaction.guild.name if interaction.guild else "",
            count=(interaction.guild.member_count or 0) if interaction.guild else 0,
        )

    async def _send_message(self, member: discord.Member, config: object, kind: str) -> None:
        if not getattr(config, "enabled", False):
            return
        channel = member.guild.get_channel(getattr(config, "channel_id", 0))
        if not isinstance(channel, discord.TextChannel):
            logger.warning("%s channel is missing or not textual", kind)
            return
        text = render_template(
            getattr(config, "message", ""),
            member=member.mention,
            user=member.name,
            guild=member.guild.name,
            count=member.guild.member_count or 0,
        )
        try:
            await channel.send(text, allowed_mentions=discord.AllowedMentions(users=True))
        except discord.HTTPException:
            logger.warning("Could not send %s message in guild %s", kind, member.guild.id)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self._send_message(member, await self.repo.get(member.guild.id), "welcome")

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self._send_message(member, await self.repo.get_leave(member.guild.id), "leave")

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if before.premium_since is not None or after.premium_since is None:
            return
        await self._send_message(after, await self.repo.get_boost(after.guild.id), "boost")


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(WelcomeCog(bot))
