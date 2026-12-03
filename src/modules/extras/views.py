"""Persistent components for the extra features."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from modules.extras.giveaways import GiveawayCog
    from modules.extras.suggestions import SuggestionCog


class GiveawayView(discord.ui.View):
    def __init__(self, cog: GiveawayCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Enter",
        emoji="🎉",
        style=discord.ButtonStyle.primary,
        custom_id="giveaway:enter",
    )
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.enter(interaction)


class SuggestionView(discord.ui.View):
    def __init__(self, cog: SuggestionCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Upvote",
        emoji="👍",
        style=discord.ButtonStyle.secondary,
        custom_id="suggestions:up",
    )
    async def upvote(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.vote(interaction, 1)

    @discord.ui.button(
        label="Downvote",
        emoji="👎",
        style=discord.ButtonStyle.secondary,
        custom_id="suggestions:down",
    )
    async def downvote(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.cog.vote(interaction, -1)
