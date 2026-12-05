"""Moderation commands: purge, kick, ban, timeout and warnings."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from modules.moderation.repository import ModerationRepository
from ui import embeds
from utils.text import truncate
from utils.time import DurationError, format_duration, parse_duration

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

MAX_TIMEOUT = timedelta(days=28)
DEFAULT_REASON = "No reason provided"


class ModerationCog(ModuleCog):
    """Server moderation."""

    module_name = "moderation"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = ModerationRepository(bot.db)

    async def _send_log(self, guild: discord.Guild, payload: discord.Embed) -> None:
        channel_id = await self.repo.get_log_channel(guild.id)
        if channel_id is None:
            return
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except discord.HTTPException:
                logger.warning("Mod log channel %s is not reachable", channel_id)
                return
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.send(embed=payload)
            except discord.HTTPException:
                logger.warning("Could not send to mod log channel %s", channel_id, exc_info=True)

    def _check_target(self, interaction: discord.Interaction, member: discord.Member) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            raise UserError("This command can only be used in a server.")

        if member.id == interaction.user.id:
            raise UserError("You cannot target yourself.")
        if self.bot.user is not None and member.id == self.bot.user.id:
            raise UserError("I cannot moderate myself.")
        if member.id == guild.owner_id:
            raise UserError("The server owner cannot be moderated.")
        if guild.me.top_role <= member.top_role:
            raise UserError("This member has a role equal to or higher than mine.")
        if interaction.user.id != guild.owner_id and interaction.user.top_role <= member.top_role:
            raise UserError(
                "You cannot moderate a member whose role is equal to or higher than yours."
            )

    def _action_embed(
        self,
        action: str,
        moderator: discord.abc.User,
        target: discord.abc.User | discord.Object,
        reason: str,
        *,
        color: int = embeds.COLOR_WARNING,
        extra: str | None = None,
    ) -> discord.Embed:
        result = embeds.embed(title=action, color=color)
        if isinstance(target, discord.abc.User):
            target_label = f"{target} (`{target.id}`)"
        else:
            target_label = f"`{target.id}`"
        result.add_field(name="Member", value=target_label, inline=True)
        result.add_field(name="Moderator", value=f"{moderator} (`{moderator.id}`)", inline=True)
        result.add_field(name="Reason", value=truncate(reason, 1000), inline=False)
        if extra:
            result.add_field(name="Details", value=extra, inline=False)
        result.timestamp = discord.utils.utcnow()
        return result

    @app_commands.command(name="purge", description="Deletes recent messages in the channel.")
    @app_commands.describe(
        amount="Number of messages to scan (1-1000)",
        member="Only delete messages from this member",
        contains="Only delete messages containing this text",
    )
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.guild_only()
    async def purge(
        self,
        interaction: discord.Interaction,
        amount: app_commands.Range[int, 1, 1000],
        member: discord.Member | None = None,
        contains: str | None = None,
    ) -> None:
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            raise UserError("This command only works in a text channel.")

        await interaction.response.defer(ephemeral=True)

        def check(message: discord.Message) -> bool:
            if member is not None and message.author.id != member.id:
                return False
            return contains is None or contains.lower() in message.content.lower()

        if member is None and contains is None:
            deleted = await channel.purge(limit=amount)
        else:
            deleted = await channel.purge(limit=amount, check=check)
        await interaction.followup.send(
            embed=embeds.success("Messages deleted", f"**{len(deleted)}** message(s) deleted."),
            ephemeral=True,
        )

    @app_commands.command(name="kick", description="Kicks a member from the server.")
    @app_commands.default_permissions(kick_members=True)
    @app_commands.checks.has_permissions(kick_members=True)
    @app_commands.guild_only()
    async def kick(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str | None = None,
    ) -> None:
        self._check_target(interaction, member)
        reason_text = reason or DEFAULT_REASON
        await member.kick(reason=f"{interaction.user}: {reason_text}")
        if interaction.guild is not None:
            await self._send_log(
                interaction.guild,
                self._action_embed("Kick", interaction.user, member, reason_text),
            )
        await interaction.response.send_message(
            embed=embeds.success("Member kicked", f"{member.mention} has been kicked."),
            ephemeral=True,
        )

    @app_commands.command(name="ban", description="Bans a member from the server.")
    @app_commands.describe(delete_days="Number of days of messages to delete (0-7)")
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.guild_only()
    async def ban(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str | None = None,
        delete_days: app_commands.Range[int, 0, 7] = 0,
    ) -> None:
        self._check_target(interaction, member)
        reason_text = reason or DEFAULT_REASON
        await member.ban(
            reason=f"{interaction.user}: {reason_text}",
            delete_message_seconds=delete_days * 86400,
        )
        if interaction.guild is not None:
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Ban",
                    interaction.user,
                    member,
                    reason_text,
                    color=embeds.COLOR_ERROR,
                    extra=f"Messages deleted: {delete_days} day(s)",
                ),
            )
        await interaction.response.send_message(
            embed=embeds.success("Member banned", f"{member.mention} has been banned."),
            ephemeral=True,
        )

    @app_commands.command(name="unban", description="Removes a user's ban.")
    @app_commands.default_permissions(ban_members=True)
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.guild_only()
    async def unban(
        self,
        interaction: discord.Interaction,
        user_id: str,
        reason: str | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        try:
            target = discord.Object(id=int(user_id))
        except ValueError as exc:
            raise UserError("The provided ID is not a valid Discord ID.") from exc

        reason_text = reason or DEFAULT_REASON
        await interaction.guild.unban(target, reason=f"{interaction.user}: {reason_text}")
        await self._send_log(
            interaction.guild,
            self._action_embed(
                "Unban",
                interaction.user,
                target,
                reason_text,
                color=embeds.COLOR_SUCCESS,
            ),
        )
        await interaction.response.send_message(
            embed=embeds.success("Ban removed", f"User `{target.id}` has been unbanned."),
            ephemeral=True,
        )

    @app_commands.command(name="timeout", description="Times out a member for a duration.")
    @app_commands.describe(duration="Duration, for example 10m, 2h or 1d (maximum 28 days)")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def timeout(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        duration: str,
        reason: str | None = None,
    ) -> None:
        self._check_target(interaction, member)
        try:
            delta = parse_duration(duration)
        except DurationError as exc:
            raise UserError(str(exc)) from exc
        if delta > MAX_TIMEOUT:
            raise UserError("The maximum timeout duration is 28 days.")

        reason_text = reason or DEFAULT_REASON
        await member.timeout(delta, reason=f"{interaction.user}: {reason_text}")
        if interaction.guild is not None:
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Timeout",
                    interaction.user,
                    member,
                    reason_text,
                    extra=f"Duration: {format_duration(delta)}",
                ),
            )
        await interaction.response.send_message(
            embed=embeds.success(
                "Member timed out",
                f"{member.mention} is timed out for **{format_duration(delta)}**.",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="untimeout", description="Ends a member's timeout.")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def untimeout(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str | None = None,
    ) -> None:
        self._check_target(interaction, member)
        reason_text = reason or DEFAULT_REASON
        await member.timeout(None, reason=f"{interaction.user}: {reason_text}")
        await interaction.response.send_message(
            embed=embeds.success("Timeout removed", f"{member.mention} can speak again."),
            ephemeral=True,
        )

    @app_commands.command(name="warn", description="Warns a member.")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warn(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str,
    ) -> None:
        self._check_target(interaction, member)
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")

        warning_id = await self.repo.add_warning(
            interaction.guild.id, member.id, interaction.user.id, reason
        )
        total = await self.repo.count_warnings(interaction.guild.id, member.id)

        try:
            await member.send(
                embed=embeds.warning(
                    f"Warning on {interaction.guild.name}",
                    f"Reason: {reason}\nTotal warnings: **{total}**",
                )
            )
        except discord.HTTPException:
            logger.debug("Could not DM warning to %s", member.id)

        await self._send_log(
            interaction.guild,
            self._action_embed(
                "Warning",
                interaction.user,
                member,
                reason,
                extra=f"ID: `#{warning_id}` — total: **{total}**",
            ),
        )
        await interaction.response.send_message(
            embed=embeds.success(
                "Warning recorded",
                f"{member.mention} received a warning (**{total}** total).",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="warnings", description="Lists a member's warnings.")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def warnings(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        entries = await self.repo.list_warnings(interaction.guild.id, member.id, limit=10)
        if not entries:
            await interaction.response.send_message(
                embed=embeds.info("Warnings", f"No warnings for {member.mention}."),
                ephemeral=True,
            )
            return

        lines = [
            f"`#{entry.id}` {discord.utils.format_dt(entry.created_at, 'd')} — "
            f"<@{entry.moderator_id}>: {truncate(entry.reason, 100)}"
            for entry in entries
        ]
        await interaction.response.send_message(
            embed=embeds.info(
                f"Warnings for {member}",
                "\n".join(lines) + "\n\n*10 most recent maximum.*",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="clearwarnings", description="Clears a member's warnings.")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.guild_only()
    async def clearwarnings(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        removed = await self.repo.clear_warnings(interaction.guild.id, member.id)
        await interaction.response.send_message(
            embed=embeds.success("Warnings cleared", f"**{removed}** warning(s) deleted."),
            ephemeral=True,
        )

    @app_commands.command(name="modlog", description="Sets the moderation log channel.")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def modlog(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        await self.repo.set_log_channel(
            interaction.guild.id, channel.id if channel is not None else None
        )
        if channel is None:
            await interaction.response.send_message(
                embed=embeds.success("Log disabled", "Actions will no longer be logged."),
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                embed=embeds.success(
                    "Log configured", f"Actions will be sent to {channel.mention}."
                ),
                ephemeral=True,
            )


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(ModerationCog(bot))
