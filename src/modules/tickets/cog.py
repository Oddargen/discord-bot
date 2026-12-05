"""Ticket panel, private channels, claims and transcripts."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.tickets.repository import TicketRepository
from modules.tickets.transcript import render_html
from modules.tickets.views import TicketControlView, TicketFormModal, TicketPanelView
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class TicketsCog(ModuleCog):
    module_name = "tickets"
    ticket = app_commands.Group(name="ticket", description="Ticket system", guild_only=True)
    form = app_commands.Group(
        name="form",
        description="Configure the questions asked when opening a ticket.",
        parent=ticket,
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.repo = TicketRepository(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()
        for view in (TicketPanelView(self), TicketControlView(self)):
            try:
                self.bot.add_view(view)
            except ValueError:
                logger.debug("Ticket view %s already registered", type(view).__name__)

    async def _is_support(self, interaction: discord.Interaction) -> bool:
        if interaction.user.guild_permissions.manage_channels:
            return True
        if interaction.guild is None:
            return False
        role_id = await self.settings.get_int(interaction.guild.id, "ticket_support_role_id")
        if role_id is None:
            return False
        role = interaction.guild.get_role(role_id)
        return role is not None and role in getattr(interaction.user, "roles", [])

    async def _already_open(self, interaction: discord.Interaction) -> bool:
        guild = interaction.guild
        if guild is None:
            return True
        existing = await self.repo.get_open_for_user(guild.id, interaction.user.id)
        if existing is None:
            return False
        channel = guild.get_channel(existing.channel_id)
        where = channel.mention if channel is not None else "an existing channel"
        await interaction.response.send_message(
            f"You already have an open ticket: {where}.", ephemeral=True
        )
        return True

    async def start_ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or await self._already_open(interaction):
            return
        questions = await self.repo.questions(guild.id)
        if questions:
            await interaction.response.send_modal(TicketFormModal(self, questions))
            return
        await self.open_ticket(interaction)

    async def open_ticket(
        self,
        interaction: discord.Interaction,
        answers: list[tuple[str, str]] | None = None,
    ) -> None:
        guild = interaction.guild
        if guild is None or await self._already_open(interaction):
            return
        category_id = await self.settings.get_int(guild.id, "ticket_category_id")
        category = guild.get_channel(category_id) if category_id is not None else None
        if not isinstance(category, discord.CategoryChannel):
            await interaction.response.send_message(
                "Tickets are not configured. An administrator must set a category in `/config`.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        number = await self.repo.next_number(guild.id)
        support_id = await self.settings.get_int(guild.id, "ticket_support_role_id")
        support = guild.get_role(support_id) if support_id is not None else None
        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                embed_links=True,
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_channels=True,
                manage_messages=True,
            ),
        }
        if support is not None:
            overwrites[support] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                manage_messages=True,
                attach_files=True,
            )
        try:
            channel = await guild.create_text_channel(
                name=f"ticket-{number:04d}",
                category=category,
                overwrites=overwrites,
                topic=f"Ticket #{number:04d} · {interaction.user} ({interaction.user.id})",
                reason=f"Ticket opened by {interaction.user}",
            )
        except discord.HTTPException:
            logger.warning(
                "Cannot create a ticket channel guild=%s user=%s number=%s",
                guild.id,
                interaction.user.id,
                number,
                exc_info=True,
            )
            await interaction.followup.send(
                "Could not create the ticket channel. Check the bot permissions and the "
                "category channel limit.",
                ephemeral=True,
            )
            return

        form_data = json.dumps(answers, ensure_ascii=False) if answers else None
        await self.repo.create(
            guild.id, channel.id, interaction.user.id, number, form_data=form_data
        )
        logger.info(
            "Ticket opened guild=%s number=%s user=%s channel=%s answers=%d",
            guild.id,
            number,
            interaction.user.id,
            channel.id,
            len(answers or []),
        )
        embed = embeds.info(
            f"Ticket #{number:04d}",
            f"Welcome {interaction.user.mention}!\nDescribe your request and the team will reply.",
        )
        if support is not None:
            embed.add_field(name="Support", value=support.mention)
        for question, answer in answers or []:
            embed.add_field(
                name=question[:256],
                value=(answer or "—")[:1024],
                inline=False,
            )
        embed.set_footer(text="Use /ticket close or the Close button.")
        await channel.send(
            content=support.mention if support is not None else None,
            embed=embed,
            view=TicketControlView(self),
        )
        await interaction.followup.send(f"Ticket created: {channel.mention}", ephemeral=True)

    async def close_ticket(
        self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None
    ) -> None:
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command must be used inside a ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "This channel is not an open ticket.", ephemeral=True
            )
            return
        if interaction.user.id != ticket.user_id and not await self._is_support(interaction):
            await interaction.response.send_message(
                "Only the ticket author or support can close it.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        messages = [message async for message in channel.history(limit=500)]
        transcript = render_html(channel.guild, ticket, messages)
        log_channel_id = await self.settings.get_int(channel.guild.id, "ticket_log_channel_id")
        log_channel = (
            channel.guild.get_channel(log_channel_id) if log_channel_id is not None else None
        )
        if isinstance(log_channel, discord.TextChannel):
            log_embed = embeds.info(
                f"Ticket #{ticket.number:04d} closed",
                f"Author: <@{ticket.user_id}> · Closed by {interaction.user.mention}",
            )
            transcript_file = discord.File(
                io.BytesIO(transcript.encode("utf-8")),
                filename=f"ticket-{ticket.number:04d}.html",
            )
            try:
                await log_channel.send(embed=log_embed, file=transcript_file)
            except discord.HTTPException:
                logger.warning(
                    "Cannot send the transcript of ticket %s in guild %s",
                    ticket.number,
                    channel.guild.id,
                    exc_info=True,
                )

        await self.repo.close(channel.id, interaction.user.id)
        logger.info(
            "Ticket closed guild=%s number=%s user=%s channel=%s by=%s",
            channel.guild.id,
            ticket.number,
            ticket.user_id,
            channel.id,
            interaction.user.id,
        )
        with contextlib.suppress(discord.HTTPException):
            await channel.send("Ticket closed. This channel will be deleted in 5 seconds.")
        await interaction.followup.send("Ticket closed, HTML transcript sent.", ephemeral=True)
        await asyncio.sleep(5)
        try:
            await channel.delete(reason=f"Ticket closed by {interaction.user}")
        except discord.HTTPException:
            logger.debug("Cannot delete ticket channel %s", channel.id, exc_info=True)

    async def claim_ticket(
        self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None
    ) -> None:
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command must be used inside a ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "This channel is not an open ticket.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Only support can claim a ticket.", ephemeral=True
            )
            return
        if ticket.claimed_by == interaction.user.id:
            await interaction.response.send_message(
                "You already claimed this ticket.", ephemeral=True
            )
            return
        await self.repo.claim(channel.id, interaction.user.id)
        logger.info(
            "Ticket claimed guild=%s number=%s channel=%s by=%s",
            channel.guild.id,
            ticket.number,
            channel.id,
            interaction.user.id,
        )
        await interaction.response.send_message(f"Ticket claimed by {interaction.user.mention}.")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is not None and ticket.status == "open":
            await self.repo.close(channel.id)
            logger.info(
                "Ticket channel deleted, closing ticket guild=%s number=%s channel=%s",
                channel.guild.id,
                ticket.number,
                channel.id,
            )

    @ticket.command(name="panel", description="Post the ticket opening panel.")
    @app_commands.default_permissions(manage_guild=True)
    async def panel(self, interaction: discord.Interaction) -> None:
        embed = embeds.info(
            "Support",
            "Need help? Click the button below to open a private ticket with the team.",
        )
        embed.set_footer(text="One open ticket per member.")
        await interaction.response.send_message(embed=embed, view=TicketPanelView(self))

    @ticket.command(name="close", description="Close the current ticket.")
    async def close(self, interaction: discord.Interaction) -> None:
        await self.close_ticket(interaction, interaction.channel)

    @ticket.command(name="claim", description="Claim the current ticket.")
    async def claim(self, interaction: discord.Interaction) -> None:
        await self.claim_ticket(interaction, interaction.channel)

    @ticket.command(name="add", description="Add a member to the ticket.")
    @app_commands.describe(member="Member to add")
    async def add(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command must be used inside a ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(interaction.channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "This channel is not an open ticket.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Only support can add a member.", ephemeral=True
            )
            return
        await interaction.channel.set_permissions(
            member,
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            attach_files=True,
        )
        await interaction.response.send_message(f"{member.mention} was added to the ticket.")

    @ticket.command(name="remove", description="Remove a member from the ticket.")
    @app_commands.describe(member="Member to remove")
    async def remove(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "This command must be used inside a ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(interaction.channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "This channel is not an open ticket.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Only support can remove a member.", ephemeral=True
            )
            return
        if member.id == ticket.user_id:
            await interaction.response.send_message(
                "Cannot remove the ticket author.", ephemeral=True
            )
            return
        await interaction.channel.set_permissions(member, overwrite=None)
        await interaction.response.send_message(f"{member.mention} was removed from the ticket.")

    @ticket.command(name="stats", description="Show ticket and support staff statistics.")
    async def stats(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        if not await self._is_support(interaction):
            raise UserError("Only support can view ticket statistics.")
        data = await self.repo.stats(guild.id)
        result = embeds.info(
            "Ticket statistics",
            f"{data.total} total · {data.open} open · {data.closed} closed · "
            f"{data.claimed} claimed",
        )
        result.add_field(name="Open", value=str(data.open), inline=True)
        result.add_field(name="Closed", value=str(data.closed), inline=True)
        result.add_field(name="Claimed", value=str(data.claimed), inline=True)
        if data.claims:
            result.add_field(
                name="Claims by staff",
                value="\n".join(f"<@{user_id}>: **{amount}**" for user_id, amount in data.claims),
                inline=False,
            )
        if data.closes:
            result.add_field(
                name="Closes by staff",
                value="\n".join(f"<@{user_id}>: **{amount}**" for user_id, amount in data.closes),
                inline=False,
            )
        result.set_footer(text=f"Server ID: {guild.id}")
        await interaction.response.send_message(embed=result)

    @form.command(name="add", description="Add a question to the ticket form.")
    @app_commands.describe(
        label="Question shown in the modal (max 45 characters)",
        placeholder="Optional hint inside the field",
        required="Whether the member must answer",
        paragraph="Use a multi-line field",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def form_add(
        self,
        interaction: discord.Interaction,
        label: str,
        placeholder: str | None = None,
        required: bool = True,
        paragraph: bool = False,
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        label = label.strip()
        if not label or len(label) > 45:
            raise UserError("The question label must be between 1 and 45 characters.")
        if placeholder is not None and len(placeholder) > 100:
            raise UserError("The placeholder must be at most 100 characters.")
        if len(await self.repo.questions(guild.id)) >= 5:
            raise UserError("A ticket form can have at most 5 questions.")
        question = await self.repo.add_question(
            guild.id, label, placeholder or None, required, paragraph
        )
        await interaction.response.send_message(
            f"Added question {question.position}: **{question.label}**.",
            ephemeral=True,
        )

    @form.command(name="remove", description="Remove a question from the ticket form.")
    @app_commands.describe(position="Question number shown by /ticket form list")
    @app_commands.default_permissions(manage_guild=True)
    async def form_remove(
        self,
        interaction: discord.Interaction,
        position: app_commands.Range[int, 1, 5],
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        if not await self.repo.remove_question(guild.id, position):
            raise UserError(f"There is no question at position {position}.")
        await interaction.response.send_message(f"Removed question {position}.", ephemeral=True)

    @form.command(name="list", description="List the ticket form questions.")
    @app_commands.default_permissions(manage_guild=True)
    async def form_list(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        questions = await self.repo.questions(guild.id)
        if not questions:
            await interaction.response.send_message(
                embed=embeds.info(
                    "Ticket form",
                    "No questions configured. The panel opens a ticket directly.",
                ),
                ephemeral=True,
            )
            return
        lines = [
            f"**{question.position}.** {question.label}"
            f" · {'required' if question.required else 'optional'}"
            f" · {'paragraph' if question.paragraph else 'short'}"
            + (f"\n   Hint: {question.placeholder}" if question.placeholder else "")
            for question in questions
        ]
        await interaction.response.send_message(
            embed=embeds.info("Ticket form", "\n".join(lines)),
            ephemeral=True,
        )

    @form.command(name="clear", description="Remove every ticket form question.")
    @app_commands.default_permissions(manage_guild=True)
    async def form_clear(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        await self.repo.clear_questions(guild.id)
        await interaction.response.send_message(
            "Ticket form cleared. The panel opens tickets directly again.",
            ephemeral=True,
        )
