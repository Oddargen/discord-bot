"""Suggestions with upvote and downvote buttons."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.extras.repository import SuggestionRepository
from modules.extras.views import SuggestionView
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

STATUS_CHOICES = [
    app_commands.Choice(name="Pending", value="pending"),
    app_commands.Choice(name="Approved", value="approved"),
    app_commands.Choice(name="Denied", value="denied"),
]


class SuggestionCog(ModuleCog):
    module_name = "extras"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = SuggestionRepository(bot.db)
        self.settings = GuildSettings(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()
        self.bot.add_view(SuggestionView(self))

    suggestion = app_commands.Group(
        name="suggestion",
        description="Submit and manage suggestions.",
        guild_only=True,
    )

    @suggestion.command(name="channel", description="Set the suggestion channel.")
    @app_commands.describe(channel="Channel where suggestions are posted")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "suggestion_channel_id", channel.id)
        await interaction.response.send_message(
            embed=embeds.success(
                "Suggestion channel set", f"Suggestions are posted in {channel.mention}."
            ),
            ephemeral=True,
        )

    @suggestion.command(name="submit", description="Submit a suggestion.")
    @app_commands.describe(text="Your suggestion")
    async def submit(
        self, interaction: discord.Interaction, text: app_commands.Range[str, 1, 1000]
    ) -> None:
        guild = interaction.guild
        if guild is None or interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        channel_id = await self.settings.get_int(interaction.guild_id, "suggestion_channel_id")
        if channel_id is None:
            raise UserError("No suggestion channel is configured. Use `/suggestion channel` first.")
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise UserError("The suggestion channel is missing or not a text channel.")

        result = embeds.info("Suggestion", text)
        await interaction.response.defer(ephemeral=True)
        result.set_footer(text=f"Suggested by {interaction.user} · 👍 0 · 👎 0 · pending")
        message = await channel.send(embed=result, view=SuggestionView(self))
        await self.repo.create(
            interaction.guild_id, message.id, channel.id, interaction.user.id, text
        )
        await interaction.followup.send(
            embed=embeds.success("Suggestion posted", f"[Jump to it]({message.jump_url})"),
            ephemeral=True,
        )

    @suggestion.command(name="status", description="Update a suggestion status.")
    @app_commands.describe(message_id="ID of the suggestion message")
    @app_commands.choices(status=STATUS_CHOICES)
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_permissions(manage_guild=True)
    async def status(
        self,
        interaction: discord.Interaction,
        message_id: int,
        status: app_commands.Choice[str],
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        if not await self.repo.set_status(interaction.guild_id, message_id, status.value):
            raise UserError("No suggestion with that message ID.")
        await interaction.response.send_message(
            embed=embeds.success("Suggestion updated", f"Status: **{status.value}**."),
            ephemeral=True,
        )

    async def vote(self, interaction: discord.Interaction, value: int) -> None:
        if interaction.guild_id is None or interaction.message is None:
            return
        suggestion = await self.repo.get(interaction.guild_id, interaction.message.id)
        if suggestion is None:
            await interaction.response.send_message(
                "This suggestion is no longer tracked.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        up, down = await self.repo.vote(
            interaction.guild_id, interaction.message.id, interaction.user.id, value
        )
        embed = (
            interaction.message.embeds[0]
            if interaction.message.embeds
            else embeds.info("Suggestion", str(suggestion["text"]))
        )
        embed.set_footer(
            text=(
                f"Suggested by <@{suggestion['author_id']}> · "
                f"👍 {up} · 👎 {down} · {suggestion['status']}"
            )
        )
        with contextlib.suppress(discord.HTTPException):
            await interaction.message.edit(embed=embed)
        await interaction.followup.send("Vote registered.", ephemeral=True)
