"""Welcome messages for new members."""

from __future__ import annotations

import asyncio
import logging
import time
from io import BytesIO
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.welcome.card import TEMPLATE_LABELS, TEMPLATES, render_card
from modules.welcome.repository import WelcomeRepository
from modules.welcome.views import WelcomePanelView
from ui import embeds
from utils.text import render_template

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

DEFAULT_MESSAGE = "Welcome {member} to **{guild}**! We are now **{count}** members."
DEFAULT_LEAVE_MESSAGE = "{member} left **{guild}**. We are now **{count}** members."
DEFAULT_BOOST_MESSAGE = "Thanks {member} for boosting **{guild}**!"
PLACEHOLDERS = "`{member}`, `{user}`, `{guild}`, `{count}`"
DEFAULT_MESSAGES = {
    "welcome": DEFAULT_MESSAGE,
    "leave": DEFAULT_LEAVE_MESSAGE,
    "boost": DEFAULT_BOOST_MESSAGE,
}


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
        existing = await self.repo.get(interaction.guild_id)
        template = existing.template if existing is not None else "aurora"
        await self.repo.set(interaction.guild_id, channel.id, text, template)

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
                f"Channel: <#{config.channel_id}>\n"
                f"Card: **{TEMPLATE_LABELS.get(config.template, 'Aurora')}**\n\n"
                f"**Message:**\n{config.message}",
            ),
            ephemeral=True,
        )

    @welcome.command(name="panel", description="Open the welcome card editor.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def panel(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get(interaction.guild.id)
        view = WelcomePanelView(
            self,
            interaction.guild,
            interaction.user.id,
            DEFAULT_MESSAGES,
            template=config.template if config is not None else "aurora",
            channel_id=config.channel_id if config is not None else None,
            message=config.message if config is not None else DEFAULT_MESSAGE,
            enabled=config.enabled if config is not None else False,
        )
        await interaction.response.send_message(embed=view.build_embed(), view=view, ephemeral=True)

    @welcome.command(name="setup", description="Configures a card in one step.")
    @app_commands.describe(
        event="Which message to configure",
        channel="Channel where the card is sent (defaults to this channel)",
        style="Card colour theme",
        message=f"Optional message. Variables: {PLACEHOLDERS}",
    )
    @app_commands.choices(
        event=[
            app_commands.Choice(name="Arrivée", value="welcome"),
            app_commands.Choice(name="Départ", value="leave"),
            app_commands.Choice(name="Boost", value="boost"),
        ],
        style=[
            app_commands.Choice(name=label, value=value) for value, label in TEMPLATE_LABELS.items()
        ],
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup(
        self,
        interaction: discord.Interaction,
        event: str = "welcome",
        channel: discord.TextChannel | None = None,
        style: str = "aurora",
        message: str | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = channel or interaction.channel
        if target is None or not hasattr(target, "send"):
            raise UserError("Choose a text channel where the card should be sent.")
        text = message or DEFAULT_MESSAGES.get(event, DEFAULT_MESSAGE)
        if len(text) > 1500:
            raise UserError("The message cannot exceed 1500 characters.")
        if style not in TEMPLATES:
            style = "aurora"
        await self.save_panel(interaction.guild.id, event, target.id, text, style)
        data = await self.render_preview(interaction.guild, interaction.user, event, style, text)
        file = discord.File(BytesIO(data), filename=f"{event}.png")
        embed = embeds.success(
            "Carte configurée",
            f"Type: **{event}**\nSalon: {target.mention}\nStyle: **{TEMPLATE_LABELS[style]}**\n\n"
            "Tu peux ajuster le texte avec `/welcome panel`.",
        )
        embed.set_image(url=f"attachment://{event}.png")
        await interaction.response.send_message(embed=embed, file=file, ephemeral=True)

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
        existing = await self.repo.get_leave(interaction.guild_id)
        template = existing.template if existing is not None else "aurora"
        await self.repo.set_leave(interaction.guild_id, channel.id, text, template)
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
                f"Channel: <#{config.channel_id}>\n"
                f"Card: **{TEMPLATE_LABELS.get(config.template, 'Aurora')}**\n\n"
                f"**Message:**\n{config.message}",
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
        existing = await self.repo.get_boost(interaction.guild_id)
        template = existing.template if existing is not None else "aurora"
        await self.repo.set_boost(interaction.guild_id, channel.id, text, template)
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
                f"Channel: <#{config.channel_id}>\n"
                f"Card: **{TEMPLATE_LABELS.get(config.template, 'Aurora')}**\n\n"
                f"**Message:**\n{config.message}",
            ),
            ephemeral=True,
        )

    async def _avatar_bytes(self, member: discord.abc.User) -> bytes | None:
        try:
            return await member.display_avatar.replace(size=256, format="png").read()
        except (discord.HTTPException, OSError):
            logger.debug("Could not read avatar for %s", member.id, exc_info=True)
            return None

    async def render_preview(
        self,
        guild: discord.Guild,
        member: discord.abc.User,
        kind: str,
        template: str,
        message: str,
    ) -> bytes:
        text = render_template(
            message,
            member=member.mention,
            user=member.name,
            guild=guild.name,
            count=guild.member_count or 0,
        )
        avatar = await self._avatar_bytes(member)
        started = time.monotonic()
        data = await asyncio.to_thread(
            render_card,
            template=template,
            kind=kind,
            member_name=getattr(member, "display_name", member.name),
            member_tag=member.name,
            guild_name=guild.name,
            member_count=guild.member_count or 0,
            message=text,
            avatar=avatar,
        )
        logger.debug(
            "Rendered %s card for guild=%s member=%s template=%s bytes=%d duration=%.0fms",
            kind,
            guild.id,
            member.id,
            template,
            len(data),
            (time.monotonic() - started) * 1000,
        )
        return data

    async def save_panel(
        self,
        guild_id: int,
        kind: str,
        channel_id: int,
        message: str,
        template: str,
    ) -> None:
        if template not in TEMPLATES:
            template = "aurora"
        if kind == "leave":
            await self.repo.set_leave(guild_id, channel_id, message, template)
        elif kind == "boost":
            await self.repo.set_boost(guild_id, channel_id, message, template)
        else:
            await self.repo.set(guild_id, channel_id, message, template)

    async def disable_panel(self, guild_id: int, kind: str) -> bool:
        if kind == "leave":
            return await self.repo.disable_leave(guild_id)
        if kind == "boost":
            return await self.repo.disable_boost(guild_id)
        return await self.repo.disable(guild_id)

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
            logger.debug("%s messages are disabled for guild %s", kind, member.guild.id)
            return
        channel = member.guild.get_channel(getattr(config, "channel_id", 0))
        if channel is None or not hasattr(channel, "send"):
            logger.warning(
                "%s channel %s is missing or not textual in guild %s",
                kind,
                getattr(config, "channel_id", 0),
                member.guild.id,
            )
            return
        text = render_template(
            getattr(config, "message", ""),
            member=member.mention,
            user=member.name,
            guild=member.guild.name,
            count=member.guild.member_count or 0,
        )
        try:
            avatar = await self._avatar_bytes(member)
            started = time.monotonic()
            data = await asyncio.to_thread(
                render_card,
                template=getattr(config, "template", "aurora"),
                kind=kind,
                member_name=getattr(member, "display_name", member.name),
                member_tag=member.name,
                guild_name=member.guild.name,
                member_count=member.guild.member_count or 0,
                message=text,
                avatar=avatar,
            )
            file = discord.File(BytesIO(data), filename=f"{kind}.png")
            embed = discord.Embed()
            embed.set_image(url=f"attachment://{kind}.png")
            await channel.send(
                embed=embed,
                file=file,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            logger.info(
                "Sent %s card guild=%s member=%s channel=%s template=%s bytes=%d duration=%.0fms",
                kind,
                member.guild.id,
                member.id,
                channel.id,
                getattr(config, "template", "aurora"),
                len(data),
                (time.monotonic() - started) * 1000,
            )
        except Exception:
            logger.warning(
                "Could not send %s card guild=%s member=%s channel=%s",
                kind,
                member.guild.id,
                member.id,
                channel.id,
                exc_info=True,
            )
            try:
                await channel.send(text, allowed_mentions=discord.AllowedMentions(users=True))
                logger.info(
                    "Sent %s text fallback guild=%s member=%s channel=%s",
                    kind,
                    member.guild.id,
                    member.id,
                    channel.id,
                )
            except discord.HTTPException:
                logger.warning(
                    "Could not send %s text fallback guild=%s member=%s channel=%s",
                    kind,
                    member.guild.id,
                    member.id,
                    channel.id,
                )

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
