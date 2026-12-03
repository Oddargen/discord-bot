"""Ticket panel, private channels, claims and transcripts."""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from guild_settings import GuildSettings
from modules.tickets.repository import Ticket, TicketRepository
from modules.tickets.views import TicketControlView, TicketPanelView
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class TicketsCog(ModuleCog):
    module_name = "tickets"
    ticket = app_commands.Group(name="ticket", description="Système de tickets", guild_only=True)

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

    async def open_ticket(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        category_id = await self.settings.get_int(guild.id, "ticket_category_id")
        category = guild.get_channel(category_id) if category_id is not None else None
        if not isinstance(category, discord.CategoryChannel):
            await interaction.response.send_message(
                "Les tickets ne sont pas configurés. Un administrateur doit "
                "définir une catégorie dans `/config`.",
                ephemeral=True,
            )
            return
        existing = await self.repo.get_open_for_user(guild.id, interaction.user.id)
        if existing is not None:
            channel = guild.get_channel(existing.channel_id)
            where = channel.mention if channel is not None else "un salon existant"
            await interaction.response.send_message(
                f"Tu as déjà un ticket ouvert : {where}.", ephemeral=True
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
                reason=f"Ticket ouvert par {interaction.user}",
            )
        except discord.HTTPException:
            logger.warning("Cannot create a ticket channel in guild %s", guild.id, exc_info=True)
            await interaction.followup.send(
                "Impossible de créer le salon du ticket. Vérifie les permissions du "
                "bot et la limite de salons de la catégorie.",
                ephemeral=True,
            )
            return

        await self.repo.create(guild.id, channel.id, interaction.user.id, number)
        embed = embeds.info(
            f"Ticket #{number:04d}",
            f"Bienvenue {interaction.user.mention} !\nDécris ta demande, l'équipe va te répondre.",
        )
        if support is not None:
            embed.add_field(name="Support", value=support.mention)
        embed.set_footer(text="Utilise /ticket close ou le bouton Fermer.")
        await channel.send(
            content=support.mention if support is not None else None,
            embed=embed,
            view=TicketControlView(self),
        )
        await interaction.followup.send(f"Ticket créé : {channel.mention}", ephemeral=True)

    async def close_ticket(
        self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None
    ) -> None:
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "Ce salon n'est pas un ticket ouvert.", ephemeral=True
            )
            return
        if interaction.user.id != ticket.user_id and not await self._is_support(interaction):
            await interaction.response.send_message(
                "Seul l'auteur du ticket ou le support peut le fermer.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        transcript = await self._transcript(channel, ticket)
        log_channel_id = await self.settings.get_int(channel.guild.id, "ticket_log_channel_id")
        log_channel = (
            channel.guild.get_channel(log_channel_id) if log_channel_id is not None else None
        )
        if isinstance(log_channel, discord.TextChannel):
            log_embed = embeds.info(
                f"Ticket #{ticket.number:04d} fermé",
                f"Auteur : <@{ticket.user_id}> · Fermé par {interaction.user.mention}",
            )
            transcript_file = discord.File(
                io.BytesIO(transcript.encode("utf-8")),
                filename=f"ticket-{ticket.number:04d}.txt",
            )
            try:
                await log_channel.send(embed=log_embed, file=transcript_file)
            except discord.HTTPException:
                logger.warning(
                    "Cannot send the transcript of ticket %s", ticket.number, exc_info=True
                )

        await self.repo.close(channel.id)
        with contextlib.suppress(discord.HTTPException):
            await channel.send("Ticket fermé. Ce salon sera supprimé dans 5 secondes.")
        await interaction.followup.send("Ticket fermé, transcript envoyé.", ephemeral=True)
        await asyncio.sleep(5)
        try:
            await channel.delete(reason=f"Ticket fermé par {interaction.user}")
        except discord.HTTPException:
            logger.debug("Cannot delete ticket channel %s", channel.id, exc_info=True)

    async def claim_ticket(
        self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None
    ) -> None:
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "Ce salon n'est pas un ticket ouvert.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Seul le support peut prendre en charge un ticket.", ephemeral=True
            )
            return
        if ticket.claimed_by == interaction.user.id:
            await interaction.response.send_message(
                "Tu as déjà pris ce ticket en charge.", ephemeral=True
            )
            return
        await self.repo.claim(channel.id, interaction.user.id)
        await interaction.response.send_message(
            f"Ticket pris en charge par {interaction.user.mention}."
        )

    async def _transcript(self, channel: discord.TextChannel, ticket: Ticket) -> str:
        lines = [
            f"Ticket #{ticket.number:04d}",
            f"Serveur : {channel.guild.name} ({channel.guild.id})",
            f"Auteur : {ticket.user_id}",
            f"Salon : #{channel.name} ({channel.id})",
            f"Ouvert le : {ticket.created_at}",
            "",
        ]
        messages = [message async for message in channel.history(limit=500)]
        if len(messages) == 500:
            lines.append("(transcript limité aux 500 derniers messages)")
            lines.append("")
        for message in reversed(messages):
            created = message.created_at.strftime("%Y-%m-%d %H:%M:%S")
            content = message.content or ""
            if message.attachments:
                content = (
                    content + " " + " ".join(attachment.url for attachment in message.attachments)
                ).strip()
            lines.append(f"[{created}] {message.author} ({message.author.id}): {content}")
        return "\n".join(lines)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        ticket = await self.repo.get_by_channel(channel.id)
        if ticket is not None and ticket.status == "open":
            await self.repo.close(channel.id)

    @ticket.command(name="panel", description="Publie le panneau d'ouverture de tickets.")
    @app_commands.default_permissions(manage_guild=True)
    async def panel(self, interaction: discord.Interaction) -> None:
        embed = embeds.info(
            "Support",
            "Besoin d'aide ? Clique sur le bouton ci-dessous pour ouvrir un "
            "ticket privé avec l'équipe.",
        )
        embed.set_footer(text="Un seul ticket ouvert par membre.")
        await interaction.response.send_message(embed=embed, view=TicketPanelView(self))

    @ticket.command(name="close", description="Ferme le ticket courant.")
    async def close(self, interaction: discord.Interaction) -> None:
        await self.close_ticket(interaction, interaction.channel)

    @ticket.command(name="claim", description="Prend en charge le ticket courant.")
    async def claim(self, interaction: discord.Interaction) -> None:
        await self.claim_ticket(interaction, interaction.channel)

    @ticket.command(name="add", description="Ajoute un membre au ticket.")
    @app_commands.describe(member="Membre à ajouter")
    async def add(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(interaction.channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "Ce salon n'est pas un ticket ouvert.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Seul le support peut ajouter un membre.", ephemeral=True
            )
            return
        await interaction.channel.set_permissions(
            member,
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            attach_files=True,
        )
        await interaction.response.send_message(f"{member.mention} a été ajouté au ticket.")

    @ticket.command(name="remove", description="Retire un membre du ticket.")
    @app_commands.describe(member="Membre à retirer")
    async def remove(self, interaction: discord.Interaction, member: discord.Member) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message(
                "Cette commande doit être utilisée dans un ticket.", ephemeral=True
            )
            return
        ticket = await self.repo.get_by_channel(interaction.channel.id)
        if ticket is None or ticket.status != "open":
            await interaction.response.send_message(
                "Ce salon n'est pas un ticket ouvert.", ephemeral=True
            )
            return
        if not await self._is_support(interaction):
            await interaction.response.send_message(
                "Seul le support peut retirer un membre.", ephemeral=True
            )
            return
        if member.id == ticket.user_id:
            await interaction.response.send_message(
                "Impossible de retirer l'auteur du ticket.", ephemeral=True
            )
            return
        await interaction.channel.set_permissions(member, overwrite=None)
        await interaction.response.send_message(f"{member.mention} a été retiré du ticket.")
