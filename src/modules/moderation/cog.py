"""Moderation commands, cases, channel controls and lockdowns."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from modules.moderation.repository import Case, LockSnapshot, ModerationRepository
from ui import embeds
from utils.text import truncate
from utils.time import DurationError, format_duration, parse_duration

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

MAX_TIMEOUT = timedelta(days=28)
DEFAULT_REASON = "No reason provided"
LOCKED_PERMISSIONS = (
    "send_messages",
    "send_messages_in_threads",
    "create_public_threads",
    "create_private_threads",
)


class ModerationCog(ModuleCog):
    """Server moderation."""

    module_name = "moderation"

    case = app_commands.Group(
        name="case", description="View and edit moderation cases.", guild_only=True
    )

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

    async def _record_case(
        self,
        guild: discord.Guild,
        action: str,
        target_id: int | None,
        moderator: discord.abc.User,
        reason: str,
        *,
        warning_id: int | None = None,
        metadata: dict | None = None,
    ) -> Case:
        case = await self.repo.add_case(
            guild.id,
            action,
            target_id,
            moderator.id,
            reason,
            warning_id=warning_id,
            metadata=metadata,
        )
        logger.info(
            "Moderation case guild=%s case=%s action=%s target=%s moderator=%s",
            guild.id,
            case.case_number,
            action,
            target_id or "channel",
            moderator.id,
        )
        return case

    @staticmethod
    def _case_label(case: Case) -> str:
        return f"Case: `#{case.case_number}`"

    def _case_embed(self, case: Case) -> discord.Embed:
        title = f"Case #{case.case_number} — {case.action}"
        target = f"<@{case.user_id}> (`{case.user_id}`)" if case.user_id else "Channel action"
        result = embeds.info(title, case.reason)
        result.add_field(name="Target", value=target, inline=True)
        result.add_field(name="Moderator", value=f"<@{case.moderator_id}>", inline=True)
        result.add_field(
            name="Created", value=discord.utils.format_dt(case.created_at, "F"), inline=True
        )
        if case.warning_id is not None:
            result.add_field(name="Warning", value=f"`#{case.warning_id}`", inline=True)
        if case.metadata:
            details = json.dumps(case.metadata, ensure_ascii=False, indent=2)[:900]
            result.add_field(name="Details", value=f"```json\n{details}\n```", inline=False)
        result.set_footer(text=f"Guild {case.guild_id}")
        return result

    @staticmethod
    def _lock_targets(channel: discord.TextChannel) -> list[discord.Role | discord.Member]:
        targets: list[discord.Role | discord.Member] = [channel.guild.default_role]
        for role in channel.guild.roles:
            if role.is_default() or role.permissions.administrator:
                continue
            targets.append(role)
        for target in channel.overwrites:
            if isinstance(target, discord.Member) and not target.guild_permissions.administrator:
                targets.append(target)
        return list(dict.fromkeys(targets))

    def _locked_overwrites(
        self, channel: discord.TextChannel, lock_id: str
    ) -> tuple[
        dict[discord.Role | discord.Member, discord.PermissionOverwrite], list[LockSnapshot]
    ]:
        overwrites = dict(channel.overwrites)
        snapshots: list[LockSnapshot] = []
        for target in self._lock_targets(channel):
            existing = overwrites.get(target)
            existed = existing is not None
            allow, deny = existing.pair() if existing is not None else (None, None)
            allow_value = allow.value if allow is not None else 0
            deny_value = deny.value if deny is not None else 0
            snapshots.append(
                LockSnapshot(
                    lock_id=lock_id,
                    channel_id=channel.id,
                    target_id=target.id,
                    target_type="role" if isinstance(target, discord.Role) else "member",
                    existed=existed,
                    allow=allow_value,
                    deny=deny_value,
                )
            )
            overwrite = discord.PermissionOverwrite.from_pair(
                discord.Permissions(allow_value), discord.Permissions(deny_value)
            )
            overwrite.update(**{name: False for name in LOCKED_PERMISSIONS})
            overwrites[target] = overwrite
        return overwrites, snapshots

    async def _restore_snapshots(
        self, guild: discord.Guild, snapshots: list[LockSnapshot], reason: str
    ) -> bool:
        success = True
        by_channel: dict[int, list[LockSnapshot]] = {}
        for snapshot in snapshots:
            by_channel.setdefault(snapshot.channel_id, []).append(snapshot)
        for channel_id, entries in by_channel.items():
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel):
                continue
            overwrites = dict(channel.overwrites)
            for snapshot in entries:
                target: discord.Role | discord.Member | None
                if snapshot.target_type == "role":
                    target = guild.get_role(snapshot.target_id)
                else:
                    target = guild.get_member(snapshot.target_id)
                if target is None:
                    continue
                if snapshot.existed:
                    overwrites[target] = discord.PermissionOverwrite.from_pair(
                        discord.Permissions(snapshot.allow), discord.Permissions(snapshot.deny)
                    )
                else:
                    overwrites.pop(target, None)
            try:
                await channel.edit(overwrites=overwrites, reason=reason)
            except discord.HTTPException:
                success = False
                logger.warning("Could not restore permissions in %s", channel_id, exc_info=True)
        return success

    async def _apply_lock(
        self,
        guild: discord.Guild,
        channels: list[discord.TextChannel],
        scope: str,
        moderator: discord.abc.User,
        reason: str,
    ) -> Case:
        if await self.repo.get_lock_state(guild.id, scope) is not None:
            raise UserError("This scope is already locked.")
        lock_id = uuid.uuid4().hex
        snapshots: list[LockSnapshot] = []
        edits: list[tuple[discord.TextChannel, dict]] = []
        for channel in channels:
            overwrites, channel_snapshots = self._locked_overwrites(channel, lock_id)
            snapshots.extend(channel_snapshots)
            edits.append((channel, overwrites))
        await self.repo.save_lock(guild.id, scope, lock_id, snapshots)
        try:
            for channel, overwrites in edits:
                await channel.edit(overwrites=overwrites, reason=f"{moderator}: {reason}")
        except Exception:
            await self._restore_snapshots(guild, snapshots, "Lock rollback")
            await self.repo.delete_lock(guild.id, scope, lock_id)
            raise
        return await self._record_case(
            guild,
            "lock",
            None,
            moderator,
            reason,
            metadata={"scope": scope, "channels": len(channels)},
        )

    async def _remove_lock(
        self,
        guild: discord.Guild,
        scope: str,
        moderator: discord.abc.User,
        reason: str,
    ) -> Case:
        state = await self.repo.get_lock_state(guild.id, scope)
        if state is None:
            raise UserError("This scope is not locked.")
        snapshots = await self.repo.get_lock_snapshots(state.lock_id)
        if not await self._restore_snapshots(guild, snapshots, f"{moderator}: {reason}"):
            raise UserError("Some channels could not be restored; the lock state was kept.")
        await self.repo.delete_lock(guild.id, scope, state.lock_id)
        return await self._record_case(
            guild,
            "unlock",
            None,
            moderator,
            reason,
            metadata={"scope": scope, "channels": len({item.channel_id for item in snapshots})},
        )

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
        text = f"**{len(deleted)}** message(s) deleted."
        if interaction.guild is not None:
            case = await self._record_case(
                interaction.guild,
                "purge",
                None,
                interaction.user,
                DEFAULT_REASON,
                metadata={"channel_id": channel.id, "deleted": len(deleted)},
            )
            text += f"\n{self._case_label(case)}"
            await self._send_log(interaction.guild, self._case_embed(case))
        await interaction.followup.send(
            embed=embeds.success("Messages deleted", text),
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
            case = await self._record_case(
                interaction.guild, "kick", member.id, interaction.user, reason_text
            )
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Kick", interaction.user, member, reason_text, extra=self._case_label(case)
                ),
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
            case = await self._record_case(
                interaction.guild,
                "ban",
                member.id,
                interaction.user,
                reason_text,
                metadata={"delete_days": delete_days},
            )
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Ban",
                    interaction.user,
                    member,
                    reason_text,
                    color=embeds.COLOR_ERROR,
                    extra=(f"Messages deleted: {delete_days} day(s)\n{self._case_label(case)}"),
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
        case = await self._record_case(
            interaction.guild, "unban", target.id, interaction.user, reason_text
        )
        await self._send_log(
            interaction.guild,
            self._action_embed(
                "Unban",
                interaction.user,
                target,
                reason_text,
                color=embeds.COLOR_SUCCESS,
                extra=self._case_label(case),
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
            case = await self._record_case(
                interaction.guild,
                "timeout",
                member.id,
                interaction.user,
                reason_text,
                metadata={"duration_seconds": int(delta.total_seconds())},
            )
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Timeout",
                    interaction.user,
                    member,
                    reason_text,
                    extra=(f"Duration: {format_duration(delta)}\n{self._case_label(case)}"),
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
        if interaction.guild is not None:
            case = await self._record_case(
                interaction.guild, "untimeout", member.id, interaction.user, reason_text
            )
            await self._send_log(
                interaction.guild,
                self._action_embed(
                    "Timeout removed",
                    interaction.user,
                    member,
                    reason_text,
                    extra=self._case_label(case),
                ),
            )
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
        case = await self.repo.add_case(
            interaction.guild.id,
            "warn",
            member.id,
            interaction.user.id,
            reason,
            warning_id=warning_id,
        )
        await self.repo.link_warning_case(warning_id, case.id)
        total = await self.repo.count_warnings(interaction.guild.id, member.id)

        try:
            await member.send(
                embed=embeds.warning(
                    f"Warning on {interaction.guild.name}",
                    f"Reason: {reason}\nCase: `#{case.case_number}`\nTotal warnings: **{total}**",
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
                extra=(f"Warning: `#{warning_id}` — {self._case_label(case)} — total: **{total}**"),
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
            f"`#{entry.case_number or entry.id}` "
            f"{discord.utils.format_dt(entry.created_at, 'd')} — "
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
        case = await self._record_case(
            interaction.guild,
            "clearwarnings",
            member.id,
            interaction.user,
            DEFAULT_REASON,
            metadata={"removed": removed},
        )
        await self._send_log(interaction.guild, self._case_embed(case))
        await interaction.response.send_message(
            embed=embeds.success(
                "Warnings cleared",
                f"**{removed}** warning(s) deleted.\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )

    @case.command(name="view", description="Show one moderation case.")
    @app_commands.describe(case_number="Case number shown in warnings and logs")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def case_view(
        self,
        interaction: discord.Interaction,
        case_number: app_commands.Range[int, 1, 1_000_000],
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        case = await self.repo.get_case(interaction.guild.id, case_number)
        if case is None:
            raise UserError(f"No case `#{case_number}` exists.")
        await interaction.response.send_message(embed=self._case_embed(case), ephemeral=True)

    @case.command(name="history", description="List recent moderation cases.")
    @app_commands.describe(member="Only show cases for this member", limit="Number of cases")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def case_history(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
        limit: app_commands.Range[int, 1, 25] = 10,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        cases = await self.repo.list_cases(
            interaction.guild.id, user_id=member.id if member else None, limit=limit
        )
        if not cases:
            await interaction.response.send_message(
                embed=embeds.info("Cases", "No case recorded."), ephemeral=True
            )
            return
        lines = []
        for case in cases:
            target = f"<@{case.user_id}>" if case.user_id else "channel"
            lines.append(
                f"`#{case.case_number}` **{case.action}** {target} — "
                f"{truncate(case.reason, 80)} — {discord.utils.format_dt(case.created_at, 'd')}"
            )
        title = f"Cases for {member}" if member else "Recent cases"
        await interaction.response.send_message(
            embed=embeds.info(title, "\n".join(lines)), ephemeral=True
        )

    @case.command(name="reason", description="Edit the reason on a moderation case.")
    @app_commands.describe(case_number="Case number", reason="New reason")
    @app_commands.default_permissions(moderate_members=True)
    @app_commands.checks.has_permissions(moderate_members=True)
    async def case_reason(
        self,
        interaction: discord.Interaction,
        case_number: app_commands.Range[int, 1, 1_000_000],
        reason: str,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if not reason.strip() or len(reason) > 1000:
            raise UserError("The reason must be between 1 and 1000 characters.")
        updated = await self.repo.set_case_reason(interaction.guild.id, case_number, reason.strip())
        if not updated:
            raise UserError(f"No case `#{case_number}` exists.")
        await interaction.response.send_message(
            embed=embeds.success("Case updated", f"Case `#{case_number}` reason changed."),
            ephemeral=True,
        )

    @app_commands.command(
        name="lock-channel", description="Only administrators can talk in this channel."
    )
    @app_commands.describe(channel="Channel to lock (defaults to the current one)", reason="Reason")
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def lock_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        reason: str | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            raise UserError("Choose a text channel.")
        scope = f"channel:{target.id}"
        if await self.repo.get_lock_state(interaction.guild.id, "server") is not None:
            raise UserError("The server is locked. Unlock the server first.")
        if await self.repo.get_lock_state(interaction.guild.id, scope) is not None:
            raise UserError(f"{target.mention} is already locked.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        case = await self._apply_lock(
            interaction.guild, [target], scope, interaction.user, reason or DEFAULT_REASON
        )
        await interaction.followup.send(
            embed=embeds.success(
                "Channel locked",
                f"Only administrators can talk in {target.mention}.\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

    @app_commands.command(
        name="unlock-channel", description="Restore talking permissions in a locked channel."
    )
    @app_commands.describe(
        channel="Channel to unlock (defaults to the current one)", reason="Reason"
    )
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def unlock_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        reason: str | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            raise UserError("Choose a text channel.")
        scope = f"channel:{target.id}"
        if await self.repo.get_lock_state(interaction.guild.id, "server") is not None:
            raise UserError("The server is locked. Unlock the server first.")
        if await self.repo.get_lock_state(interaction.guild.id, scope) is None:
            raise UserError(f"{target.mention} is not locked.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        case = await self._remove_lock(
            interaction.guild, scope, interaction.user, reason or DEFAULT_REASON
        )
        await interaction.followup.send(
            embed=embeds.success(
                "Channel unlocked",
                f"Talking permissions restored in {target.mention}.\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

    @app_commands.command(
        name="lock-server", description="Only administrators can talk in every text channel."
    )
    @app_commands.describe(reason="Reason")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def lock_server(
        self, interaction: discord.Interaction, reason: str | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        channels = list(interaction.guild.text_channels)
        if not channels:
            raise UserError("There is no text channel to lock.")
        if await self.repo.get_lock_state(interaction.guild.id, "server") is not None:
            raise UserError("The server is already locked.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        case = await self._apply_lock(
            interaction.guild, channels, "server", interaction.user, reason or DEFAULT_REASON
        )
        await interaction.followup.send(
            embed=embeds.success(
                "Server locked",
                f"Only administrators can talk in **{len(channels)}** text channel(s).\n"
                f"{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

    @app_commands.command(
        name="unlock-server", description="Restore talking permissions in every text channel."
    )
    @app_commands.describe(reason="Reason")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.guild_only()
    async def unlock_server(
        self, interaction: discord.Interaction, reason: str | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if await self.repo.get_lock_state(interaction.guild.id, "server") is None:
            raise UserError("The server is not locked.")
        await interaction.response.defer(ephemeral=True, thinking=True)
        case = await self._remove_lock(
            interaction.guild, "server", interaction.user, reason or DEFAULT_REASON
        )
        await interaction.followup.send(
            embed=embeds.success(
                "Server unlocked",
                f"Talking permissions restored.\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

    @app_commands.command(name="slowmode", description="Set slowmode on a text channel.")
    @app_commands.describe(
        seconds="Slowmode in seconds (0 disables it)",
        channel="Channel to edit (defaults to the current one)",
        reason="Reason",
    )
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.checks.has_permissions(manage_channels=True)
    @app_commands.guild_only()
    async def slowmode(
        self,
        interaction: discord.Interaction,
        seconds: app_commands.Range[int, 0, 21600],
        channel: discord.TextChannel | None = None,
        reason: str | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            raise UserError("Choose a text channel.")
        reason_text = reason or DEFAULT_REASON
        await target.edit(slowmode_delay=seconds, reason=f"{interaction.user}: {reason_text}")
        case = await self._record_case(
            interaction.guild,
            "slowmode",
            None,
            interaction.user,
            reason_text,
            metadata={"channel_id": target.id, "seconds": seconds},
        )
        await interaction.response.send_message(
            embed=embeds.success(
                "Slowmode updated",
                f"{target.mention}: **{seconds}s**\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

    @app_commands.command(name="nick", description="Change or reset a member's nickname.")
    @app_commands.describe(
        member="Member to rename", nickname="New nickname; leave empty to reset", reason="Reason"
    )
    @app_commands.default_permissions(manage_nicknames=True)
    @app_commands.checks.has_permissions(manage_nicknames=True)
    @app_commands.guild_only()
    async def nick(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        nickname: str | None = None,
        reason: str | None = None,
    ) -> None:
        self._check_target(interaction, member)
        if nickname is not None and (not nickname.strip() or len(nickname) > 32):
            raise UserError("The nickname must be between 1 and 32 characters.")
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        reason_text = reason or DEFAULT_REASON
        await member.edit(
            nick=nickname.strip() if nickname else None, reason=f"{interaction.user}: {reason_text}"
        )
        case = await self._record_case(
            interaction.guild,
            "nick",
            member.id,
            interaction.user,
            reason_text,
            metadata={"nickname": nickname or None},
        )
        await interaction.response.send_message(
            embed=embeds.success(
                "Nickname updated",
                f"{member.mention} → **{nickname or 'reset'}**\n{self._case_label(case)}",
            ),
            ephemeral=True,
        )
        await self._send_log(interaction.guild, self._case_embed(case))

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
