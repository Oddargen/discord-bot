"""Private activity log fed by Discord gateway events."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from log_setup import (
    CONSOLE_WEBHOOK_KEY,
    GLOBAL_SETTINGS_GUILD_ID,
    get_webhook_url,
    mask_webhook_url,
    set_webhook_url,
    validate_webhook_url,
)
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

_AUDIT_ACTIONS = {
    action
    for name in (
        "bot_add",
        "bot_remove",
        "integration_create",
        "integration_delete",
        "integration_update",
        "automod_rule_create",
        "automod_rule_update",
        "automod_rule_delete",
        "command_permissions_update",
    )
    if (action := getattr(discord.AuditLogAction, name, None)) is not None
}


class ConsoleWebhookModal(discord.ui.Modal, title="Console log webhook"):
    def __init__(self, cog: LogsCog) -> None:
        super().__init__()
        self.cog = cog
        self.url = discord.ui.TextInput(
            label="Webhook URL",
            placeholder="https://discord.com/api/webhooks/...",
            max_length=500,
        )
        self.add_item(self.url)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            await self.cog.set_console_webhook(self.url.value)
        except UserError as exc:
            await interaction.response.send_message(
                embed=embeds.error("Webhook not configured", str(exc)), ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=embeds.success(
                "Console webhook enabled",
                f"Bot logs are now sent to `{mask_webhook_url(self.url.value)}`.",
            ),
            ephemeral=True,
        )


class LogsCog(ModuleCog):
    module_name = "logs"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    logs = app_commands.Group(
        name="logs",
        description="Configure the activity log.",
        guild_only=True,
    )
    webhook = app_commands.Group(
        name="webhook",
        description="Configure the console log webhook (bot owner).",
        parent=logs,
    )

    @logs.command(name="channel", description="Set the activity log channel.")
    @app_commands.default_permissions(manage_guild=True)
    async def set_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "log_channel_id", channel.id)
        await interaction.response.send_message(
            embed=embeds.success(
                "Log channel set", f"Activity will be logged in {channel.mention}."
            ),
            ephemeral=True,
        )

    @logs.command(name="disable", description="Disable the activity log.")
    @app_commands.default_permissions(manage_guild=True)
    async def disable(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "log_channel_id", None)
        await interaction.response.send_message(
            embed=embeds.success("Activity log disabled"), ephemeral=True
        )

    @logs.command(name="status", description="Show the activity log status.")
    async def status(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None or interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        channel = await self._channel(interaction.guild)
        text = (
            "No activity log channel is configured."
            if channel is None
            else f"Activity is logged in {channel.mention}."
        )
        console = "enabled" if get_webhook_url() is not None else "disabled"
        text += f"\nConsole webhook: **{console}**."
        await interaction.response.send_message(
            embed=embeds.info("Activity log", text), ephemeral=True
        )

    async def _owner_only(self, interaction: discord.Interaction) -> None:
        if not await self.bot.is_owner(interaction.user):
            raise UserError("Only the bot owner can configure console logging.")

    async def set_console_webhook(self, url: str) -> None:
        url = url.strip()
        if not validate_webhook_url(url):
            raise UserError("That is not a valid Discord webhook URL.")
        set_webhook_url(url)
        await self.settings.set(GLOBAL_SETTINGS_GUILD_ID, CONSOLE_WEBHOOK_KEY, url)
        logger.info("Console log webhook enabled")

    @webhook.command(name="set", description="Set the console log webhook.")
    async def webhook_set(self, interaction: discord.Interaction) -> None:
        await self._owner_only(interaction)
        await interaction.response.send_modal(ConsoleWebhookModal(self))

    @webhook.command(name="disable", description="Disable the console log webhook.")
    async def webhook_disable(self, interaction: discord.Interaction) -> None:
        await self._owner_only(interaction)
        set_webhook_url(None)
        await self.settings.set(GLOBAL_SETTINGS_GUILD_ID, CONSOLE_WEBHOOK_KEY, None)
        await interaction.response.send_message(
            embed=embeds.success("Console webhook disabled"), ephemeral=True
        )

    @webhook.command(name="status", description="Show the console log webhook status.")
    async def webhook_status(self, interaction: discord.Interaction) -> None:
        await self._owner_only(interaction)
        active = get_webhook_url()
        stored = await self.settings.get(GLOBAL_SETTINGS_GUILD_ID, CONSOLE_WEBHOOK_KEY)
        if active is None:
            text = "No console webhook is configured."
        else:
            text = f"Active: `{mask_webhook_url(active)}`"
            if stored is None:
                text += "\nSource: `LOG_WEBHOOK_URL` environment variable."
        await interaction.response.send_message(
            embed=embeds.info("Console log webhook", text), ephemeral=True
        )

    @webhook.command(name="test", description="Send a test line to the console webhook.")
    async def webhook_test(self, interaction: discord.Interaction) -> None:
        await self._owner_only(interaction)
        if get_webhook_url() is None:
            raise UserError("Configure a console webhook first.")
        logger.info("Console webhook test from Oddargen")
        await interaction.response.send_message(
            embed=embeds.success("Test queued", "Check the webhook channel."), ephemeral=True
        )

    async def _channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        channel_id = await self.settings.get_int(guild.id, "log_channel_id")
        if channel_id is None:
            logger.debug("No activity log channel configured for guild %s", guild.id)
            return None
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            logger.warning(
                "Activity log channel %s is missing or not textual in guild %s",
                channel_id,
                guild.id,
            )
            return None
        return channel

    async def _send(self, channel: discord.TextChannel, embed: discord.Embed) -> None:
        try:
            await channel.send(embed=embed)
            logger.info(
                "Activity event guild=%s channel=%s title=%s",
                channel.guild.id,
                channel.id,
                embed.title or "event",
            )
        except discord.HTTPException:
            logger.warning(
                "Cannot write activity event to channel %s in guild %s",
                channel.id,
                channel.guild.id,
                exc_info=True,
            )

    @staticmethod
    def _embed(
        title: str, description: str | None = None, color: int = embeds.COLOR_INFO
    ) -> discord.Embed:
        result = embeds.embed(title=title, description=description, color=color)
        result.timestamp = discord.utils.utcnow()
        return result

    async def _audit_entry(
        self,
        guild: discord.Guild,
        action: discord.AuditLogAction,
        target_id: int,
    ) -> discord.AuditLogEntry | None:
        try:
            async for entry in guild.audit_logs(limit=6, action=action):
                if entry.target is not None and entry.target.id == target_id:
                    return entry
        except (discord.Forbidden, discord.HTTPException):
            logger.debug("Cannot read audit log for %s", action, exc_info=True)
        return None

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        channel = await self._channel(message.guild)
        if channel is None or message.channel.id == channel.id:
            return
        result = self._embed(
            "Message deleted",
            truncate(message.content or "*no text*", 1024),
            embeds.COLOR_ERROR,
        )
        result.add_field(name="Author", value=f"{message.author} (`{message.author.id}`)")
        result.add_field(name="Channel", value=message.channel.mention)
        if message.attachments:
            result.add_field(
                name="Attachments",
                value="\n".join(f"`{attachment.filename}`" for attachment in message.attachments)[
                    :1024
                ],
            )
        if message.stickers:
            result.add_field(
                name="Stickers", value=", ".join(sticker.name for sticker in message.stickers)
            )
        if message.embeds:
            result.add_field(name="Embeds", value=str(len(message.embeds)))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if after.guild is None or after.author.bot:
            return
        if (
            before.content == after.content
            and before.attachments == after.attachments
            and before.embeds == after.embeds
        ):
            return
        channel = await self._channel(after.guild)
        if channel is None or after.channel.id == channel.id:
            return
        result = self._embed(
            "Message edited", f"[Jump to message]({after.jump_url})", embeds.COLOR_WARNING
        )
        result.add_field(
            name="Before", value=truncate(before.content or "*empty*", 1024), inline=False
        )
        result.add_field(
            name="After", value=truncate(after.content or "*empty*", 1024), inline=False
        )
        result.add_field(name="Author", value=f"{after.author} (`{after.author.id}`)")
        result.add_field(name="Channel", value=after.channel.mention)
        if before.attachments or after.attachments:
            result.add_field(
                name="Attachments",
                value=(f"Before: {len(before.attachments)} · After: {len(after.attachments)}"),
            )
        if before.embeds or after.embeds:
            result.add_field(
                name="Embeds",
                value=f"Before: {len(before.embeds)} · After: {len(after.embeds)}",
            )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed(
            "Member joined", f"{member.mention} (`{member.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(
            name="Account created",
            value=f"{discord.utils.format_dt(member.created_at, 'R')} "
            f"({discord.utils.format_dt(member.created_at, 'f')})",
        )
        result.add_field(name="Members", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        result = self._embed("Member left", f"{member} (`{member.id}`)", embeds.COLOR_WARNING)
        if member.joined_at is not None:
            result.add_field(name="Joined", value=discord.utils.format_dt(member.joined_at, "R"))
        roles = [role.mention for role in member.roles if role != member.guild.default_role]
        if roles:
            result.add_field(name="Roles", value=", ".join(roles)[:1024], inline=False)
        entry = await self._audit_entry(member.guild, discord.AuditLogAction.kick, member.id)
        if entry is not None:
            if entry.user is not None:
                result.add_field(name="Moderator", value=f"{entry.user} (`{entry.user.id}`)")
            if entry.reason:
                result.add_field(name="Reason", value=truncate(entry.reason, 1024), inline=False)
        result.add_field(name="Members", value=str(member.guild.member_count or "?"))
        result.set_thumbnail(url=member.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.nick != after.nick:
            changes.append(f"Nickname: `{before.nick or '—'}` → `{after.nick or '—'}`")
        added = [role.mention for role in after.roles if role not in before.roles]
        removed = [role.mention for role in before.roles if role not in after.roles]
        if added:
            changes.append("Roles added: " + ", ".join(added))
        if removed:
            changes.append("Roles removed: " + ", ".join(removed))
        if before.timed_out_until != after.timed_out_until:
            changes.append(
                "Timeout: "
                + (
                    discord.utils.format_dt(after.timed_out_until, "R")
                    if after.timed_out_until
                    else "removed"
                )
            )
        if before.guild_avatar != after.guild_avatar:
            changes.append("Server avatar changed")
        if not changes:
            return
        result = self._embed(
            "Member updated",
            f"{after.mention} (`{after.id}`)\n" + "\n".join(changes)[:2048],
            embeds.COLOR_WARNING,
        )
        result.set_thumbnail(url=after.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Member banned", f"{user} (`{user.id}`)", embeds.COLOR_ERROR)
        entry = await self._audit_entry(guild, discord.AuditLogAction.ban, user.id)
        if entry is not None:
            if entry.user is not None:
                result.add_field(name="Moderator", value=f"{entry.user} (`{entry.user.id}`)")
            if entry.reason:
                result.add_field(name="Reason", value=truncate(entry.reason, 1024), inline=False)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed("Member unbanned", f"{user} (`{user.id}`)", embeds.COLOR_SUCCESS)
        entry = await self._audit_entry(guild, discord.AuditLogAction.unban, user.id)
        if entry is not None:
            if entry.user is not None:
                result.add_field(name="Moderator", value=f"{entry.user} (`{entry.user.id}`)")
            if entry.reason:
                result.add_field(name="Reason", value=truncate(entry.reason, 1024), inline=False)
        result.set_thumbnail(url=user.display_avatar.url)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Channel created", f"{channel.mention} (`{channel.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(name="Type", value=str(channel.type))
        if getattr(channel, "category", None) is not None:
            result.add_field(name="Category", value=channel.category.name)
        result.add_field(name="Position", value=str(channel.position))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        result = self._embed(
            "Channel deleted", f"`{channel.name}` (`{channel.id}`)", embeds.COLOR_ERROR
        )
        result.add_field(name="Type", value=str(channel.type))
        if getattr(channel, "category", None) is not None:
            result.add_field(name="Category", value=channel.category.name)
        result.add_field(name="Position", value=str(channel.position))
        await self._send(log_channel, result)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if not messages or messages[0].guild is None:
            return
        channel = await self._channel(messages[0].guild)
        if channel is None or messages[0].channel.id == channel.id:
            return
        result = self._embed(
            "Messages bulk deleted",
            f"**{len(messages)}** message(s) in {messages[0].channel.mention}",
            embeds.COLOR_ERROR,
        )
        result.add_field(
            name="Authors",
            value=", ".join(
                sorted({f"{message.author} (`{message.author.id}`)" for message in messages})
            )[:1024],
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_channel_update(
        self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel
    ) -> None:
        channel = await self._channel(after.guild)
        if channel is None or after.id == channel.id:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if getattr(before, "topic", None) != getattr(after, "topic", None):
            changes.append("Topic changed")
        if getattr(before, "nsfw", None) != getattr(after, "nsfw", None):
            changes.append(
                f"NSFW: `{getattr(before, 'nsfw', None)}` → `{getattr(after, 'nsfw', None)}`"
            )
        if getattr(before, "slowmode_delay", None) != getattr(after, "slowmode_delay", None):
            changes.append(
                f"Slowmode: `{getattr(before, 'slowmode_delay', 0)}s` → "
                f"`{getattr(after, 'slowmode_delay', 0)}s`"
            )
        if getattr(before, "category_id", None) != getattr(after, "category_id", None):
            changes.append("Category changed")
        if before.position != after.position:
            changes.append(f"Position: `{before.position}` → `{after.position}`")
        for attribute, label in (
            ("bitrate", "Bitrate"),
            ("user_limit", "User limit"),
            ("rtc_region", "RTC region"),
            ("video_quality_mode", "Video quality"),
            ("default_auto_archive_duration", "Auto archive"),
        ):
            old = getattr(before, attribute, None)
            new = getattr(after, attribute, None)
            if old != new:
                changes.append(f"{label}: `{old}` → `{new}`")
        if before.overwrites != after.overwrites:
            changes.append("Permission overwrites changed")
        if not changes:
            return
        result = self._embed(
            "Channel updated",
            f"{after.mention} (`{after.id}`)\n" + "\n".join(changes),
            embeds.COLOR_WARNING,
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_create(self, thread: discord.Thread) -> None:
        channel = await self._channel(thread.guild)
        if channel is None:
            return
        parent = thread.parent.mention if thread.parent else "?"
        result = self._embed(
            "Thread created",
            f"{thread.mention} (`{thread.id}`) in {parent}",
            embeds.COLOR_SUCCESS,
        )
        if thread.owner is not None:
            result.add_field(name="Owner", value=f"{thread.owner} (`{thread.owner.id}`)")
        result.add_field(name="Type", value=str(thread.type))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_delete(self, thread: discord.Thread) -> None:
        channel = await self._channel(thread.guild)
        if channel is None:
            return
        result = self._embed(
            "Thread deleted", f"`{thread.name}` (`{thread.id}`)", embeds.COLOR_ERROR
        )
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.archived != after.archived:
            changes.append(f"Archived: `{before.archived}` → `{after.archived}`")
        if before.locked != after.locked:
            changes.append(f"Locked: `{before.locked}` → `{after.locked}`")
        if before.slowmode_delay != after.slowmode_delay:
            changes.append(f"Slowmode: `{before.slowmode_delay}s` → `{after.slowmode_delay}s`")
        if before.auto_archive_duration != after.auto_archive_duration:
            changes.append(
                f"Auto archive: `{before.auto_archive_duration}min` → "
                f"`{after.auto_archive_duration}min`"
            )
        if not changes:
            return
        await self._send(
            channel,
            self._embed(
                "Thread updated", f"{after.mention}\n" + "\n".join(changes), embeds.COLOR_WARNING
            ),
        )

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed("Role created", f"{role.mention} (`{role.id}`)", embeds.COLOR_SUCCESS)
        result.add_field(name="Color", value=str(role.color))
        result.add_field(name="Hoisted", value=str(role.hoist))
        result.add_field(name="Mentionable", value=str(role.mentionable))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role) -> None:
        channel = await self._channel(role.guild)
        if channel is None:
            return
        result = self._embed("Role deleted", f"`{role.name}` (`{role.id}`)", embeds.COLOR_ERROR)
        result.add_field(name="Color", value=str(role.color))
        result.add_field(name="Hoisted", value=str(role.hoist))
        result.add_field(name="Mentionable", value=str(role.mentionable))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_role_update(self, before: discord.Role, after: discord.Role) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.color != after.color:
            changes.append(f"Color: `{before.color}` → `{after.color}`")
        if before.hoist != after.hoist:
            changes.append(f"Hoisted: `{before.hoist}` → `{after.hoist}`")
        if before.mentionable != after.mentionable:
            changes.append(f"Mentionable: `{before.mentionable}` → `{after.mentionable}`")
        changed_permissions = before.permissions.value ^ after.permissions.value
        if changed_permissions:
            names = [
                name
                for name, _ in after.permissions
                if changed_permissions & discord.Permissions.VALID_FLAGS.get(name, 0)
            ]
            changes.append("Permissions: " + ", ".join(names)[:1024])
        if not changes:
            return
        result = self._embed(
            "Role updated", f"{after.mention} (`{after.id}`)", embeds.COLOR_WARNING
        )
        result.description = "\n".join(changes)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_guild_update(self, before: discord.Guild, after: discord.Guild) -> None:
        channel = await self._channel(after)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.owner_id != after.owner_id:
            changes.append(f"Owner: <@{before.owner_id}> → <@{after.owner_id}>")
        if before.icon != after.icon:
            changes.append("Icon changed")
        if before.banner != after.banner:
            changes.append("Banner changed")
        if before.description != after.description:
            changes.append("Description changed")
        if before.verification_level != after.verification_level:
            changes.append(
                f"Verification: `{before.verification_level}` → `{after.verification_level}`"
            )
        if before.default_notifications != after.default_notifications:
            changes.append("Default notifications changed")
        if getattr(before.afk_channel, "id", None) != getattr(after.afk_channel, "id", None):
            changes.append("AFK channel changed")
        if getattr(before.system_channel, "id", None) != getattr(after.system_channel, "id", None):
            changes.append("System channel changed")
        if before.preferred_locale != after.preferred_locale:
            changes.append(f"Locale: `{before.preferred_locale}` → `{after.preferred_locale}`")
        if not changes:
            return
        await self._send(
            channel,
            self._embed("Server updated", "\n".join(changes), embeds.COLOR_WARNING),
        )

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        guild = self.bot.get_guild(invite.guild.id) if invite.guild else None
        if guild is None:
            return
        channel = await self._channel(guild)
        if channel is None:
            return
        result = self._embed(
            "Invite created",
            f"`{invite.code}` in {getattr(invite.channel, 'mention', invite.channel)}",
            embeds.COLOR_SUCCESS,
        )
        if invite.inviter is not None:
            result.add_field(name="Creator", value=f"{invite.inviter} (`{invite.inviter.id}`)")
        result.add_field(name="Uses", value=f"{invite.uses or 0}/{invite.max_uses or '∞'}")
        result.add_field(name="Max age", value=f"{invite.max_age or 'never'}s")
        result.add_field(name="Temporary", value=str(invite.temporary))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_invite_delete(self, invite: discord.Invite) -> None:
        guild = self.bot.get_guild(invite.guild.id) if invite.guild else None
        if guild is None:
            return
        channel = await self._channel(guild)
        if channel is None:
            return
        await self._send(
            channel,
            self._embed(
                "Invite deleted",
                f"`{invite.code}` in {getattr(invite.channel, 'mention', invite.channel)}",
                embeds.COLOR_ERROR,
            ),
        )

    @commands.Cog.listener()
    async def on_guild_emojis_update(
        self, guild: discord.Guild, before: list[discord.Emoji], after: list[discord.Emoji]
    ) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        before_ids = {emoji.id for emoji in before}
        after_ids = {emoji.id for emoji in after}
        added = [emoji.name for emoji in after if emoji.id not in before_ids]
        removed = [emoji.name for emoji in before if emoji.id not in after_ids]
        if not added and not removed:
            return
        lines = []
        if added:
            lines.append("Added: " + ", ".join(added))
        if removed:
            lines.append("Removed: " + ", ".join(removed))
        await self._send(
            channel,
            self._embed("Emojis updated", "\n".join(lines), embeds.COLOR_WARNING),
        )

    @commands.Cog.listener()
    async def on_guild_stickers_update(
        self, guild: discord.Guild, before: list[discord.Sticker], after: list[discord.Sticker]
    ) -> None:
        channel = await self._channel(guild)
        if channel is None:
            return
        before_ids = {sticker.id for sticker in before}
        after_ids = {sticker.id for sticker in after}
        added = [sticker.name for sticker in after if sticker.id not in before_ids]
        removed = [sticker.name for sticker in before if sticker.id not in after_ids]
        if not added and not removed:
            return
        lines = []
        if added:
            lines.append("Added: " + ", ".join(added))
        if removed:
            lines.append("Removed: " + ", ".join(removed))
        await self._send(
            channel,
            self._embed("Stickers updated", "\n".join(lines), embeds.COLOR_WARNING),
        )

    @commands.Cog.listener()
    async def on_scheduled_event_create(self, event: discord.ScheduledEvent) -> None:
        channel = await self._channel(event.guild)
        if channel is None:
            return
        result = self._embed(
            "Scheduled event created", f"**{event.name}** (`{event.id}`)", embeds.COLOR_SUCCESS
        )
        result.add_field(name="Starts", value=discord.utils.format_dt(event.start_time, "f"))
        if event.channel is not None:
            result.add_field(name="Channel", value=event.channel.mention)
        if event.location:
            result.add_field(name="Location", value=truncate(event.location, 1024))
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_scheduled_event_update(
        self, before: discord.ScheduledEvent, after: discord.ScheduledEvent
    ) -> None:
        channel = await self._channel(after.guild)
        if channel is None:
            return
        changes: list[str] = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if before.description != after.description:
            changes.append("Description changed")
        if before.start_time != after.start_time:
            changes.append("Start time changed")
        if before.end_time != after.end_time:
            changes.append("End time changed")
        if before.status != after.status:
            changes.append(f"Status: `{before.status}` → `{after.status}`")
        if getattr(before.channel, "id", None) != getattr(after.channel, "id", None):
            changes.append("Channel changed")
        if before.location != after.location:
            changes.append("Location changed")
        if not changes:
            return
        await self._send(
            channel,
            self._embed(
                "Scheduled event updated",
                f"**{after.name}** (`{after.id}`)\n" + "\n".join(changes),
                embeds.COLOR_WARNING,
            ),
        )

    @commands.Cog.listener()
    async def on_scheduled_event_delete(self, event: discord.ScheduledEvent) -> None:
        channel = await self._channel(event.guild)
        if channel is None:
            return
        await self._send(
            channel,
            self._embed(
                "Scheduled event deleted",
                f"**{event.name}** (`{event.id}`)",
                embeds.COLOR_ERROR,
            ),
        )

    @commands.Cog.listener()
    async def on_webhooks_update(self, channel: discord.abc.GuildChannel) -> None:
        log_channel = await self._channel(channel.guild)
        if log_channel is None:
            return
        await self._send(
            log_channel,
            self._embed(
                "Webhooks updated",
                f"Webhooks changed in {channel.mention} (`{channel.id}`)",
                embeds.COLOR_WARNING,
            ),
        )

    @commands.Cog.listener()
    async def on_audit_log_entry_create(self, entry: discord.AuditLogEntry) -> None:
        if entry.action not in _AUDIT_ACTIONS:
            return
        channel = await self._channel(entry.guild)
        if channel is None:
            return
        result = self._embed(
            "Audit log",
            f"**{entry.action.name.replace('_', ' ').title()}**",
            embeds.COLOR_INFO,
        )
        if entry.user is not None:
            result.add_field(name="Moderator", value=f"{entry.user} (`{entry.user.id}`)")
        if entry.target is not None:
            result.add_field(name="Target", value=truncate(str(entry.target), 1024))
        if entry.reason:
            result.add_field(name="Reason", value=truncate(entry.reason, 1024), inline=False)
        await self._send(channel, result)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        channel = await self._channel(member.guild)
        if channel is None:
            return
        if before.channel == after.channel:
            changes: list[str] = []
            for attribute, label in (
                ("self_mute", "self mute"),
                ("self_deaf", "self deaf"),
                ("self_stream", "stream"),
                ("self_video", "video"),
                ("mute", "server mute"),
                ("deaf", "server deaf"),
            ):
                old = getattr(before, attribute, None)
                new = getattr(after, attribute, None)
                if old != new:
                    changes.append(f"{label}: `{old}` → `{new}`")
            if changes:
                where = after.channel.mention if after.channel else "no channel"
                await self._send(
                    channel,
                    self._embed(
                        "Voice",
                        f"{member.mention} in {where}\n" + "\n".join(changes),
                        embeds.COLOR_INFO,
                    ),
                )
            return
        if before.channel is None and after.channel is not None:
            description = f"{member.mention} joined {after.channel.mention}"
            color = embeds.COLOR_SUCCESS
        elif before.channel is not None and after.channel is None:
            description = f"{member.mention} left {before.channel.mention}"
            color = embeds.COLOR_WARNING
        else:
            description = f"{member.mention}: {before.channel.mention} → {after.channel.mention}"
            color = embeds.COLOR_INFO
        await self._send(channel, self._embed("Voice", description, color))
