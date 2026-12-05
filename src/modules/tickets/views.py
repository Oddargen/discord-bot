"""Persistent ticket components and the opening form."""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord

from modules.tickets.repository import TicketQuestion

if TYPE_CHECKING:
    from modules.tickets.cog import TicketsCog


class TicketFormModal(discord.ui.Modal):
    """Collect the configured questions before creating the channel."""

    def __init__(self, cog: TicketsCog, questions: list[TicketQuestion]) -> None:
        super().__init__(title="Open a ticket")
        self.cog = cog
        self.questions = questions
        for question in questions:
            self.add_item(
                discord.ui.TextInput(
                    label=question.label[:45],
                    placeholder=question.placeholder,
                    required=question.required,
                    style=(
                        discord.TextStyle.paragraph
                        if question.paragraph
                        else discord.TextStyle.short
                    ),
                    max_length=1000 if question.paragraph else 200,
                )
            )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        answers = [
            (question.label, str(item.value))
            for question, item in zip(self.questions, self.children, strict=True)
        ]
        await self.cog.open_ticket(interaction, answers)


class TicketPanelView(discord.ui.View):
    """Posted by ``/ticket panel``; stays usable across restarts."""

    def __init__(self, cog: TicketsCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Open a ticket",
        emoji="🎫",
        style=discord.ButtonStyle.primary,
        custom_id="tickets:open",
    )
    async def open_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.start_ticket(interaction)


class TicketControlView(discord.ui.View):
    """Posted inside every ticket channel."""

    def __init__(self, cog: TicketsCog) -> None:
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(
        label="Close",
        emoji="🔒",
        style=discord.ButtonStyle.danger,
        custom_id="tickets:close",
    )
    async def close_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.close_ticket(interaction, interaction.channel)

    @discord.ui.button(
        label="Claim",
        emoji="🙋",
        style=discord.ButtonStyle.secondary,
        custom_id="tickets:claim",
    )
    async def claim_ticket(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self.cog.claim_ticket(interaction, interaction.channel)
