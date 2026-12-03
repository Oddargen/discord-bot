"""Persistent ticket components."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from modules.tickets.cog import TicketsCog


class TicketPanelView(discord.ui.View):
    """Posted by ``/ticket panel``; stays usable across restarts."""

    def __init__(self, cog: TicketsCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Ouvrir un ticket",
        emoji="🎫",
        style=discord.ButtonStyle.primary,
        custom_id="tickets:open",
    )
    async def open_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.open_ticket(interaction)


class TicketControlView(discord.ui.View):
    """Posted inside every ticket channel."""

    def __init__(self, cog: TicketsCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Fermer",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="tickets:close",
    )
    async def close_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.close_ticket(interaction, interaction.channel)

    @discord.ui.button(
        label="Prendre en charge",
        emoji="🙋",
        style=discord.ButtonStyle.secondary,
        custom_id="tickets:claim",
    )
    async def claim_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.claim_ticket(interaction, interaction.channel)
