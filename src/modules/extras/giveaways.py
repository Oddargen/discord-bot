"""Giveaways with an Enter button."""

from __future__ import annotations

import logging
import random
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from cog import ModuleCog
from errors import UserError
from modules.extras.repository import GiveawayRepository
from modules.extras.views import GiveawayView
from ui import embeds
from utils.time import DurationError, format_duration, parse_duration

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class GiveawayCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = GiveawayRepository(bot.db)

    async def cog_load(self) -> None:
        self.bot.add_view(GiveawayView(self))

    giveaway = app_commands.Group(
        name="giveaway",
        description="Start, end and reroll giveaways.",
        guild_only=True,
    )

    @giveaway.command(name="start", description="Start a giveaway.")
    @app_commands.describe(
        prize="What is being given away",
        duration="How long it lasts, such as 30m or 2h",
        winners="Number of winners",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def start(
        self,
        interaction: discord.Interaction,
        prize: str,
        duration: str,
        winners: app_commands.Range[int, 1, 20] = 1,
    ) -> None:
        try:
            delta = parse_duration(duration)
        except DurationError as exc:
            raise UserError(str(exc)) from exc
        if (
            interaction.guild is None
            or interaction.guild_id is None
            or not isinstance(interaction.channel, discord.TextChannel)
        ):
            raise UserError("This command can only be used in a server text channel.")

        await interaction.response.defer(ephemeral=True)
        ends_at = datetime.now(UTC) + delta
        result = embeds.info(
            f"🎉 Giveaway — {prize}",
            f"Ends {discord.utils.format_dt(ends_at, 'R')} · **{winners}** winner(s)\n"
            "Click **Enter** to participate.",
        )
        result.set_footer(text=f"Hosted by {interaction.user}")
        message = await interaction.channel.send(embed=result, view=GiveawayView(self))
        await self.repo.create(
            interaction.guild_id,
            message.id,
            interaction.channel.id,
            prize,
            winners,
            interaction.user.id,
            ends_at,
        )
        await interaction.followup.send(
            embed=embeds.success(
                "Giveaway started",
                f"Ends in {format_duration(delta)}: [jump to the giveaway]({message.jump_url}).",
            ),
            ephemeral=True,
        )

    @giveaway.command(name="end", description="End a giveaway now.")
    @app_commands.describe(message_id="ID of the giveaway message")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def end(self, interaction: discord.Interaction, message_id: int) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        giveaway = await self.repo.get(interaction.guild_id, message_id)
        if giveaway is None:
            raise UserError("No giveaway with that message ID.")
        if giveaway["ended"]:
            raise UserError("This giveaway is already ended.")
        await interaction.response.defer(ephemeral=True)
        await self.finish(giveaway)
        await interaction.followup.send(
            embed=embeds.success("Giveaway ended", "The winners were drawn."),
            ephemeral=True,
        )

    @giveaway.command(name="reroll", description="Draw new winners for an ended giveaway.")
    @app_commands.describe(message_id="ID of the giveaway message")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def reroll(self, interaction: discord.Interaction, message_id: int) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        giveaway = await self.repo.get(interaction.guild_id, message_id)
        if giveaway is None:
            raise UserError("No giveaway with that message ID.")
        entries = await self.repo.entries(interaction.guild_id, message_id)
        if not entries:
            raise UserError("No one entered this giveaway.")
        await interaction.response.defer(ephemeral=True)
        winners = random.sample(entries, min(int(giveaway["winners"]), len(entries)))
        channel = self.bot.get_channel(int(giveaway["channel_id"]))
        if isinstance(channel, discord.TextChannel):
            await channel.send(
                f"🎉 Reroll for **{giveaway['prize']}** — "
                + ", ".join(f"<@{user_id}>" for user_id in winners)
            )
        await interaction.followup.send(
            embed=embeds.success("Giveaway rerolled", "New winners were drawn."),
            ephemeral=True,
        )

    async def enter(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None or interaction.message is None:
            return
        giveaway = await self.repo.get(interaction.guild_id, interaction.message.id)
        if giveaway is None or giveaway["ended"]:
            await interaction.response.send_message("This giveaway is closed.", ephemeral=True)
            return
        added = await self.repo.enter(
            interaction.guild_id, interaction.message.id, interaction.user.id
        )
        await interaction.response.send_message(
            "You are in!" if added else "You already entered.", ephemeral=True
        )

    async def finish(self, giveaway: dict[str, object]) -> None:
        guild_id = int(giveaway["guild_id"])
        message_id = int(giveaway["message_id"])
        entries = await self.repo.entries(guild_id, message_id)
        winners = (
            random.sample(entries, min(int(giveaway["winners"]), len(entries))) if entries else []
        )
        await self.repo.set_ended(guild_id, message_id)

        channel = self.bot.get_channel(int(giveaway["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            message = await channel.fetch_message(message_id)
            embed = (
                message.embeds[0]
                if message.embeds
                else embeds.info("Giveaway", str(giveaway["prize"]))
            )
            embed.title = f"🎉 Giveaway ended — {giveaway['prize']}"
            embed.description = "Winners: " + (
                ", ".join(f"<@{user_id}>" for user_id in winners) if winners else "no participant"
            )
            await message.edit(embed=embed, view=None)
        except discord.HTTPException:
            logger.warning("Cannot edit giveaway %s", message_id, exc_info=True)

        text = f"🎉 Giveaway **{giveaway['prize']}** — "
        text += (
            "winners: " + ", ".join(f"<@{user_id}>" for user_id in winners)
            if winners
            else "no participant."
        )
        try:
            await channel.send(text)
        except discord.HTTPException:
            logger.warning("Cannot announce giveaway %s", message_id, exc_info=True)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.check.is_running():
            self.check.start()

    async def cog_unload(self) -> None:
        self.check.cancel()

    @tasks.loop(seconds=30)
    async def check(self) -> None:
        now = datetime.now(UTC).isoformat()
        for giveaway in await self.repo.due(now):
            await self.finish(giveaway)

    @check.before_loop
    async def before_check(self) -> None:
        await self.bot.wait_until_ready()
