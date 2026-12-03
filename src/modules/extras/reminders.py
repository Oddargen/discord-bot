"""Personal reminders delivered by the bot."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from cog import ModuleCog
from errors import UserError
from modules.extras.repository import ReminderRepository
from ui import embeds
from utils.time import DurationError, format_duration, parse_duration

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class ReminderCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = ReminderRepository(bot.db)

    reminder = app_commands.Group(
        name="reminder",
        description="Personal reminders.",
        guild_only=True,
    )

    @reminder.command(name="create", description="Create a reminder.")
    @app_commands.describe(when="Delay such as 30m, 2h or 1d", text="What to remind you about")
    async def create(
        self,
        interaction: discord.Interaction,
        when: str,
        text: app_commands.Range[str, 1, 500],
    ) -> None:
        try:
            delta = parse_duration(when)
        except DurationError as exc:
            raise UserError(str(exc)) from exc
        if interaction.channel_id is None:
            raise UserError("This command can only be used in a channel.")
        remind_at = datetime.now(UTC) + delta
        reminder_id = await self.repo.create(
            interaction.user.id,
            interaction.guild_id,
            interaction.channel_id,
            text,
            remind_at,
        )
        await interaction.response.send_message(
            embed=embeds.success(
                "Reminder set",
                f"**#{reminder_id}** in {format_duration(delta)} "
                f"({discord.utils.format_dt(remind_at, 'R')}).",
            ),
            ephemeral=True,
        )

    @reminder.command(name="list", description="List your reminders.")
    async def list_reminders(self, interaction: discord.Interaction) -> None:
        rows = await self.repo.list(interaction.user.id)
        if not rows:
            text = "You have no reminders."
        else:
            lines = []
            for row in rows:
                try:
                    when = discord.utils.format_dt(
                        datetime.fromisoformat(str(row["remind_at"])), "R"
                    )
                except ValueError:
                    when = str(row["remind_at"])
                lines.append(f"**#{row['id']}** — {when} — {row['text']}")
            text = "\n".join(lines)
        await interaction.response.send_message(
            embed=embeds.info("Your reminders", text), ephemeral=True
        )

    @reminder.command(name="delete", description="Delete one of your reminders.")
    @app_commands.describe(reminder_id="Reminder number shown by /reminder list")
    async def delete(self, interaction: discord.Interaction, reminder_id: int) -> None:
        if not await self.repo.delete(reminder_id, interaction.user.id):
            raise UserError(f"No reminder #{reminder_id}.")
        await interaction.response.send_message(
            embed=embeds.success("Reminder deleted", f"Reminder #{reminder_id} was removed."),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.check.is_running():
            self.check.start()

    async def cog_unload(self) -> None:
        self.check.cancel()

    @tasks.loop(seconds=30)
    async def check(self) -> None:
        now = datetime.now(UTC).isoformat()
        for reminder in await self.repo.due(now):
            channel = self.bot.get_channel(int(reminder["channel_id"]))
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(int(reminder["channel_id"]))
                except discord.HTTPException:
                    channel = None
            if isinstance(channel, discord.abc.Messageable):
                try:
                    await channel.send(
                        f"⏰ <@{reminder['user_id']}> reminder: {reminder['text']}",
                        allowed_mentions=discord.AllowedMentions(users=True),
                    )
                except discord.HTTPException:
                    logger.warning("Cannot send reminder %s", reminder["id"], exc_info=True)
            await self.repo.delete_id(int(reminder["id"]))

    @check.before_loop
    async def before_check(self) -> None:
        await self.bot.wait_until_ready()
