"""Interactive /config panel."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord

from ui import embeds

if TYPE_CHECKING:
    from modules.config.cog import ConfigCog

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

SECTIONS = {
    "logs": ("📋", "Logs", "Salon privé pour l'activité du serveur"),
    "tickets": ("🎫", "Tickets", "Catégorie, rôle support et transcripts"),
    "github": ("🐙", "GitHub", "Dépôts suivis et salon des notifications"),
    "stats": ("📊", "Stats", "Salon vocal compteur de membres"),
}


def _channel(guild: discord.Guild, value: str | None) -> discord.abc.GuildChannel | None:
    if not value:
        return None
    try:
        return guild.get_channel(int(value))
    except ValueError:
        return None


def _channel_label(guild: discord.Guild, value: str | None) -> str:
    if not value:
        return "non configuré"
    channel = _channel(guild, value)
    return channel.mention if channel is not None else f"`{value}` (introuvable)"


def _role_label(guild: discord.Guild, value: str | None) -> str:
    if not value:
        return "non configuré"
    try:
        role = guild.get_role(int(value))
    except ValueError:
        role = None
    return role.mention if role is not None else f"`{value}` (introuvable)"


class ConfigView(discord.ui.View):
    """One panel, one section at a time, saved on every interaction."""

    def __init__(self, cog: ConfigCog, guild: discord.Guild) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.section = "logs"
        self.last_data: dict[str, str] = {}
        self._build()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id != self.guild.id:
            await interaction.response.send_message(
                "Cette configuration appartient à un autre serveur.", ephemeral=True
            )
            return False
        return True

    def _build(self) -> None:
        self.clear_items()
        select = discord.ui.Select(
            placeholder="Choisir une section",
            row=0,
            options=[
                discord.SelectOption(
                    label=label,
                    value=key,
                    description=description,
                    emoji=emoji,
                    default=key == self.section,
                )
                for key, (emoji, label, description) in SECTIONS.items()
            ],
        )
        select.callback = self._on_section
        self.add_item(select)

        if self.section == "logs":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="log_channel_id",
                    placeholder="Salon de logs",
                    channel_types=[discord.ChannelType.text],
                    row=1,
                )
            )
            self.add_item(
                _ClearButton(self, key="log_channel_id", label="Désactiver les logs", row=2)
            )
        elif self.section == "tickets":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="ticket_category_id",
                    placeholder="Catégorie des tickets",
                    channel_types=[discord.ChannelType.category],
                    row=1,
                )
            )
            self.add_item(
                _RoleSelect(
                    self,
                    key="ticket_support_role_id",
                    placeholder="Rôle support",
                    row=2,
                )
            )
            self.add_item(
                _ChannelSelect(
                    self,
                    key="ticket_log_channel_id",
                    placeholder="Salon des transcripts",
                    channel_types=[discord.ChannelType.text],
                    row=3,
                )
            )
        elif self.section == "github":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="github_channel_id",
                    placeholder="Salon des notifications",
                    channel_types=[discord.ChannelType.text],
                    row=1,
                )
            )
            self.add_item(_ReposButton(self, row=2))
        elif self.section == "stats":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="stats_channel_id",
                    placeholder="Salon vocal compteur",
                    channel_types=[discord.ChannelType.voice],
                    row=1,
                )
            )
            self.add_item(
                _ClearButton(self, key="stats_channel_id", label="Désactiver le compteur", row=2)
            )

    async def _on_section(self, interaction: discord.Interaction) -> None:
        self.section = interaction.data["values"][0]
        self._build()
        await interaction.response.edit_message(embed=await self.render(), view=self)

    async def save(self, key: str, value: int | str | None) -> None:
        await self.cog.settings.set(self.guild.id, key, value)

    async def render(self) -> discord.Embed:
        data = await self.cog.settings.all(self.guild.id)
        self.last_data = data
        transcripts = _channel_label(self.guild, data.get("ticket_log_channel_id"))
        result = embeds.info(
            "Configuration",
            "Choisis une section, puis les salons et rôles à utiliser. "
            "Chaque changement est enregistré immédiatement.",
        )
        result.add_field(
            name="📋 Logs",
            value=f"Salon : {_channel_label(self.guild, data.get('log_channel_id'))}",
            inline=False,
        )
        result.add_field(
            name="🎫 Tickets",
            value="\n".join(
                [
                    f"Catégorie : {_channel_label(self.guild, data.get('ticket_category_id'))}",
                    f"Rôle support : {_role_label(self.guild, data.get('ticket_support_role_id'))}",
                    f"Transcripts : {transcripts}",
                ]
            ),
            inline=False,
        )
        repos = data.get("github_repos") or ""
        result.add_field(
            name="🐙 GitHub",
            value="\n".join(
                [
                    f"Salon : {_channel_label(self.guild, data.get('github_channel_id'))}",
                    "Dépôts : "
                    + (
                        ", ".join(f"`{repo}`" for repo in repos.split(","))
                        if repos
                        else "non configuré"
                    ),
                ]
            ),
            inline=False,
        )
        result.add_field(
            name="📊 Stats",
            value=f"Compteur : {_channel_label(self.guild, data.get('stats_channel_id'))}",
            inline=False,
        )
        result.set_footer(text="Les valeurs non configurées sont ignorées par les modules.")
        return result


class _ChannelSelect(discord.ui.ChannelSelect):
    def __init__(
        self,
        view: ConfigView,
        *,
        key: str,
        placeholder: str,
        channel_types: list[discord.ChannelType],
        row: int,
    ) -> None:
        super().__init__(
            placeholder=placeholder,
            channel_types=channel_types,
            min_values=1,
            max_values=1,
            row=row,
        )
        self.view_ref = view
        self.key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view_ref.save(self.key, self.values[0].id)
        await interaction.response.edit_message(
            embed=await self.view_ref.render(), view=self.view_ref
        )


class _RoleSelect(discord.ui.RoleSelect):
    def __init__(self, view: ConfigView, *, key: str, placeholder: str, row: int) -> None:
        super().__init__(placeholder=placeholder, min_values=1, max_values=1, row=row)
        self.view_ref = view
        self.key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view_ref.save(self.key, self.values[0].id)
        await interaction.response.edit_message(
            embed=await self.view_ref.render(), view=self.view_ref
        )


class _ClearButton(discord.ui.Button):
    def __init__(self, view: ConfigView, *, key: str, label: str, row: int) -> None:
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=row)
        self.view_ref = view
        self.key = key

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.view_ref.save(self.key, None)
        await interaction.response.edit_message(
            embed=await self.view_ref.render(), view=self.view_ref
        )


class _ReposButton(discord.ui.Button):
    def __init__(self, view: ConfigView, *, row: int) -> None:
        super().__init__(label="Dépôts suivis", style=discord.ButtonStyle.primary, row=row)
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_ReposModal(self.view_ref))


class _ReposModal(discord.ui.Modal, title="Dépôts GitHub suivis"):
    def __init__(self, view: ConfigView) -> None:
        super().__init__()
        self.view_ref = view
        self.repos = discord.ui.TextInput(
            label="owner/repo, séparés par des virgules",
            placeholder="Oddargen/discord-bot",
            default=view.last_data.get("github_repos", ""),
            required=False,
            max_length=400,
        )
        self.add_item(self.repos)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        candidates = [
            item.strip()
            for item in (self.repos.value or "").replace(";", ",").split(",")
            if item.strip()
        ]
        valid = [item for item in candidates if REPO_RE.match(item)]
        invalid = [item for item in candidates if not REPO_RE.match(item)]
        await self.view_ref.save("github_repos", ",".join(valid) if valid else None)
        lines: list[str] = []
        if valid:
            lines.append("Dépôts enregistrés : " + ", ".join(f"`{repo}`" for repo in valid))
        if invalid:
            lines.append(
                "Ignorés (format `owner/repo` attendu) : "
                + ", ".join(f"`{repo}`" for repo in invalid)
            )
        await interaction.response.send_message(
            "\n".join(lines) or "Aucun dépôt configuré.", ephemeral=True
        )
