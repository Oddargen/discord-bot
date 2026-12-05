"""Automod message filters and raid watch."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from modules.automod.repository import AutomodConfig, AutomodRepository
from modules.automod.rules import SpamTracker, detect_violations
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class AutomodCog(ModuleCog):
    module_name = "automod"

    automod = app_commands.Group(
        name="automod",
        description="Configure spam, invite, link, mention and raid protection.",
        guild_only=True,
    )
    exempt = app_commands.Group(
        name="exempt",
        description="Manage automod channel and role exemptions.",
        parent=automod,
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = AutomodRepository(bot.db)
        self.spam = SpamTracker()

    async def _log(self, guild: discord.Guild, config: AutomodConfig, embed: discord.Embed) -> None:
        if config.log_channel_id is None:
            logger.debug("Automod log channel is not configured for guild %s", guild.id)
            return
        channel = guild.get_channel(config.log_channel_id)
        if not isinstance(channel, discord.TextChannel):
            logger.warning(
                "Automod log channel %s is missing or not textual in guild %s",
                config.log_channel_id,
                guild.id,
            )
            return
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            logger.warning("Cannot write automod log to %s", channel.id, exc_info=True)

    async def _is_exempt(self, message: discord.Message) -> bool:
        author = message.author
        if not isinstance(author, discord.Member):
            return True
        guild = message.guild
        if guild is None:
            return True
        if author.id == guild.owner_id:
            return True
        if author.guild_permissions.administrator or author.guild_permissions.manage_messages:
            return True
        channels = await self.repo.list_exempt_channels(guild.id)
        if message.channel.id in channels:
            return True
        parent_id = getattr(message.channel, "parent_id", None)
        if parent_id is not None and parent_id in channels:
            return True
        exempt_roles = set(await self.repo.list_exempt_roles(guild.id))
        return any(role.id in exempt_roles for role in author.roles)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        config = await self.repo.get(message.guild.id)
        if not config.enabled or await self._is_exempt(message):
            return
        effective = config.effective()
        violations: list[str] = []
        if effective.spam_enabled and self.spam.hit(
            message.guild.id,
            message.author.id,
            limit=effective.spam_limit,
            window=effective.spam_window,
        ):
            violations.append("spam")
        violations.extend(
            detect_violations(
                message.content or "",
                mention_count=len(message.mentions) + len(message.role_mentions),
                mention_everyone=message.mention_everyone,
                config=effective,
            )
        )
        if not violations:
            return
        self.spam.reset(message.guild.id, message.author.id)
        reason = ", ".join(dict.fromkeys(violations))
        logger.info(
            "Automod action guild=%s channel=%s user=%s reason=%s message=%s",
            message.guild.id,
            message.channel.id,
            message.author.id,
            reason,
            message.id,
        )
        try:
            await message.delete()
        except discord.HTTPException:
            logger.warning(
                "Cannot delete automod message %s in channel %s", message.id, message.channel.id
            )
        embed = embeds.warning(
            "Automod action",
            f"{message.author.mention} in {message.channel.mention}: **{reason}**",
        )
        embed.add_field(name="Message", value=truncate(message.content or "*empty*", 1024))
        await self._log(message.guild, config, embed)
        try:
            await message.channel.send(  # type: ignore[union-attr]
                embed=embeds.warning(
                    "Message removed",
                    f"{message.author.mention}: **{reason}**.",
                ),
                allowed_mentions=discord.AllowedMentions.none(),
                delete_after=8,
            )
        except discord.HTTPException:
            logger.debug("Cannot send automod notice in %s", message.channel.id)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        config = await self.repo.get(member.guild.id)
        if not config.enabled or not config.raid_mode:
            return
        age = discord.utils.utcnow() - member.created_at
        if age >= timedelta(days=config.raid_account_age_days):
            return
        embed = embeds.warning(
            "Raid watch",
            f"{member.mention} joined with an account created "
            f"{discord.utils.format_dt(member.created_at, 'R')}.",
        )
        embed.add_field(name="Account age", value=f"{age.days} day(s)")
        embed.add_field(name="Members", value=str(member.guild.member_count or "?"))
        logger.info(
            "Raid watch guild=%s user=%s account_age_days=%d",
            member.guild.id,
            member.id,
            age.days,
        )
        await self._log(member.guild, config, embed)

    @automod.command(name="status", description="Show automod settings.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def status(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get(interaction.guild.id)
        await interaction.response.send_message(
            embed=await self._status_embed(interaction.guild, config), ephemeral=True
        )

    @automod.command(name="enable", description="Enable automod in this server.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def enable(self, interaction: discord.Interaction) -> None:
        await self._set_enabled(interaction, True)

    @automod.command(name="disable", description="Disable automod in this server.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        await self._set_enabled(interaction, False)

    async def _set_enabled(self, interaction: discord.Interaction, enabled: bool) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.update(interaction.guild.id, enabled=enabled)
        await interaction.response.send_message(
            embed=await self._status_embed(interaction.guild, config), ephemeral=True
        )

    @automod.command(name="config", description="Change automod filters and limits.")
    @app_commands.describe(
        spam="Detect repeated messages",
        invites="Delete Discord invite links",
        links="Delete other links",
        mentions="Delete mass mentions",
        caps="Delete messages written in caps",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def config_command(
        self,
        interaction: discord.Interaction,
        spam: bool | None = None,
        invites: bool | None = None,
        links: bool | None = None,
        mentions: bool | None = None,
        caps: bool | None = None,
        spam_limit: app_commands.Range[int, 2, 20] | None = None,
        spam_window: app_commands.Range[int, 2, 60] | None = None,
        mention_limit: app_commands.Range[int, 2, 20] | None = None,
        caps_percent: app_commands.Range[int, 30, 100] | None = None,
        caps_min_length: app_commands.Range[int, 5, 100] | None = None,
        raid_account_age_days: app_commands.Range[int, 1, 90] | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        changes: dict[str, object] = {}
        for key, value in (
            ("spam_enabled", spam),
            ("invites_enabled", invites),
            ("links_enabled", links),
            ("mentions_enabled", mentions),
            ("caps_enabled", caps),
            ("spam_limit", spam_limit),
            ("spam_window", spam_window),
            ("mention_limit", mention_limit),
            ("caps_percent", caps_percent),
            ("caps_min_length", caps_min_length),
            ("raid_account_age_days", raid_account_age_days),
        ):
            if value is not None:
                changes[key] = value
        config = await self.repo.get(interaction.guild.id)
        if changes:
            config = await self.repo.update(interaction.guild.id, **changes)
        await interaction.response.send_message(
            embed=await self._status_embed(interaction.guild, config), ephemeral=True
        )

    @automod.command(name="raid", description="Enable, disable or inspect raid mode.")
    @app_commands.describe(action="on, off or status")
    @app_commands.choices(
        action=[
            app_commands.Choice(name="on", value="on"),
            app_commands.Choice(name="off", value="off"),
            app_commands.Choice(name="status", value="status"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def raid(self, interaction: discord.Interaction, action: str) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.get(interaction.guild.id)
        if action == "on":
            config = await self.repo.update(interaction.guild.id, raid_mode=True, enabled=True)
        elif action == "off":
            config = await self.repo.update(interaction.guild.id, raid_mode=False)
        await interaction.response.send_message(
            embed=await self._status_embed(interaction.guild, config), ephemeral=True
        )

    @automod.command(name="log", description="Set or clear the automod log channel.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def log_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        config = await self.repo.update(
            interaction.guild.id, log_channel_id=channel.id if channel else None
        )
        text = f"Automod logs go to {channel.mention}." if channel else "Automod logs disabled."
        await interaction.response.send_message(
            embed=embeds.success("Automod log", text), ephemeral=True
        )
        await self._log(
            interaction.guild, config, embeds.info("Automod log", "Log channel updated.")
        )

    @exempt.command(name="channel", description="Add, remove or list exempt channels.")
    @app_commands.describe(action="add, remove or list", channel="Channel to exempt")
    @app_commands.choices(
        action=[
            app_commands.Choice(name="add", value="add"),
            app_commands.Choice(name="remove", value="remove"),
            app_commands.Choice(name="list", value="list"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def exempt_channel(
        self,
        interaction: discord.Interaction,
        action: str,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if action == "list":
            ids = await self.repo.list_exempt_channels(interaction.guild.id)
            text = "\n".join(f"<#{item}>" for item in ids) or "No exempt channel."
            await interaction.response.send_message(
                embed=embeds.info("Exempt channels", text), ephemeral=True
            )
            return
        if channel is None:
            raise UserError("Choose a channel.")
        changed = (
            await self.repo.add_exempt_channel(interaction.guild.id, channel.id)
            if action == "add"
            else await self.repo.remove_exempt_channel(interaction.guild.id, channel.id)
        )
        if not changed:
            raise UserError("This channel was already in the requested state.")
        await interaction.response.send_message(
            embed=embeds.success("Exempt channel", f"{channel.mention}: {action}."),
            ephemeral=True,
        )

    @exempt.command(name="role", description="Add, remove or list exempt roles.")
    @app_commands.describe(action="add, remove or list", role="Role to exempt")
    @app_commands.choices(
        action=[
            app_commands.Choice(name="add", value="add"),
            app_commands.Choice(name="remove", value="remove"),
            app_commands.Choice(name="list", value="list"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def exempt_role(
        self,
        interaction: discord.Interaction,
        action: str,
        role: discord.Role | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if action == "list":
            ids = await self.repo.list_exempt_roles(interaction.guild.id)
            text = "\n".join(f"<@&{item}>" for item in ids) or "No exempt role."
            await interaction.response.send_message(
                embed=embeds.info("Exempt roles", text), ephemeral=True
            )
            return
        if role is None:
            raise UserError("Choose a role.")
        changed = (
            await self.repo.add_exempt_role(interaction.guild.id, role.id)
            if action == "add"
            else await self.repo.remove_exempt_role(interaction.guild.id, role.id)
        )
        if not changed:
            raise UserError("This role was already in the requested state.")
        await interaction.response.send_message(
            embed=embeds.success("Exempt role", f"{role.mention}: {action}."),
            ephemeral=True,
        )

    async def _status_embed(self, guild: discord.Guild, config: AutomodConfig) -> discord.Embed:
        effective = config.effective()
        filters = (
            ", ".join(
                name
                for name, enabled in (
                    ("spam", effective.spam_enabled),
                    ("invites", effective.invites_enabled),
                    ("links", effective.links_enabled),
                    ("mentions", effective.mentions_enabled),
                    ("caps", effective.caps_enabled),
                )
                if enabled
            )
            or "none"
        )
        result = embeds.info(
            "Automod",
            f"State: **{'enabled' if config.enabled else 'disabled'}** · "
            f"Raid mode: **{'on' if config.raid_mode else 'off'}**",
        )
        result.add_field(name="Filters", value=filters, inline=False)
        result.add_field(
            name="Limits",
            value=(
                f"Spam: {effective.spam_limit}/{effective.spam_window}s · "
                f"Mentions: {effective.mention_limit} · "
                f"Caps: {effective.caps_percent}% / {effective.caps_min_length} chars"
            ),
            inline=False,
        )
        result.add_field(
            name="Log channel",
            value=f"<#{config.log_channel_id}>" if config.log_channel_id else "not set",
            inline=True,
        )
        result.add_field(
            name="Exemptions",
            value=(
                f"{len(await self.repo.list_exempt_channels(guild.id))} channel(s), "
                f"{len(await self.repo.list_exempt_roles(guild.id))} role(s)"
            ),
            inline=True,
        )
        if config.raid_mode:
            result.add_field(
                name="Raid watch",
                value=f"Accounts younger than {config.raid_account_age_days} day(s) are logged.",
                inline=False,
            )
        return result
