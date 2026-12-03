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
    "logs": ("📋", "Logs", "Private channel for server activity"),
    "tickets": ("🎫", "Tickets", "Category, support role and transcripts"),
    "github": ("🐙", "GitHub", "Tracked repositories and notification channel"),
    "stats": ("📊", "Stats", "Voice member counter channel"),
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
        return "not configured"
    channel = _channel(guild, value)
    return channel.mention if channel is not None else f"`{value}` (not found)"


def _role_label(guild: discord.Guild, value: str | None) -> str:
    if not value:
        return "not configured"
    try:
        role = guild.get_role(int(value))
    except ValueError:
        role = None
    return role.mention if role is not None else f"`{value}` (not found)"


class ConfigView(discord.ui.View):
    """One panel, one section at a time, saved on every interaction."""

    def __init__(self, cog: ConfigCog, guild: discord.Guild, section: str = "logs") -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.section = section
        self.last_data: dict[str, str] = {}
        self._build()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id != self.guild.id:
            await interaction.response.send_message(
                "This configuration belongs to another server.", ephemeral=True
            )
            return False
        return True

    def _build(self) -> None:
        self.clear_items()
        select = discord.ui.Select(
            placeholder="Choose a section",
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
                    placeholder="Log channel",
                    channel_types=[discord.ChannelType.text],
                    row=1,
                )
            )
            self.add_item(_ClearButton(self, key="log_channel_id", label="Disable logs", row=2))
        elif self.section == "tickets":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="ticket_category_id",
                    placeholder="Ticket category",
                    channel_types=[discord.ChannelType.category],
                    row=1,
                )
            )
            self.add_item(
                _RoleSelect(
                    self,
                    key="ticket_support_role_id",
                    placeholder="Support role",
                    row=2,
                )
            )
            self.add_item(
                _ChannelSelect(
                    self,
                    key="ticket_log_channel_id",
                    placeholder="Transcript channel",
                    channel_types=[discord.ChannelType.text],
                    row=3,
                )
            )
        elif self.section == "github":
            self.add_item(
                _ChannelSelect(
                    self,
                    key="github_channel_id",
                    placeholder="Notification channel",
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
                    placeholder="Counter voice channel",
                    channel_types=[discord.ChannelType.voice],
                    row=1,
                )
            )
            self.add_item(
                _ClearButton(self, key="stats_channel_id", label="Disable counter", row=2)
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
            "Pick a section, then the channels and roles to use. "
            "Every change is saved immediately.",
        )
        result.add_field(
            name="📋 Logs",
            value=f"Channel: {_channel_label(self.guild, data.get('log_channel_id'))}",
            inline=False,
        )
        result.add_field(
            name="🎫 Tickets",
            value="\n".join(
                [
                    f"Category: {_channel_label(self.guild, data.get('ticket_category_id'))}",
                    f"Support role: {_role_label(self.guild, data.get('ticket_support_role_id'))}",
                    f"Transcripts: {transcripts}",
                ]
            ),
            inline=False,
        )
        repos = data.get("github_repos") or ""
        result.add_field(
            name="🐙 GitHub",
            value="\n".join(
                [
                    f"Channel: {_channel_label(self.guild, data.get('github_channel_id'))}",
                    "Repositories: "
                    + (
                        ", ".join(f"`{repo}`" for repo in repos.split(","))
                        if repos
                        else "not configured"
                    ),
                ]
            ),
            inline=False,
        )
        result.add_field(
            name="📊 Stats",
            value=f"Counter: {_channel_label(self.guild, data.get('stats_channel_id'))}",
            inline=False,
        )
        result.set_footer(text="Unconfigured values are ignored by the modules.")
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
        super().__init__(label="Tracked repositories", style=discord.ButtonStyle.primary, row=row)
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(_ReposModal(self.view_ref))


class _ReposModal(discord.ui.Modal, title="Tracked GitHub repositories"):
    def __init__(self, view: ConfigView) -> None:
        super().__init__()
        self.view_ref = view
        self.repos = discord.ui.TextInput(
            label="owner/repo, comma separated",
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
            lines.append("Saved repositories: " + ", ".join(f"`{repo}`" for repo in valid))
        if invalid:
            lines.append(
                "Ignored (expected `owner/repo` format): "
                + ", ".join(f"`{repo}`" for repo in invalid)
            )
        await interaction.response.send_message(
            "\n".join(lines) or "No repository configured.", ephemeral=True
        )
