"""Interactive editor for welcome cards."""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

import discord

from errors import UserError
from modules.welcome.card import TEMPLATE_LABELS, TEMPLATES
from ui import embeds

if TYPE_CHECKING:
    from modules.welcome.cog import WelcomeCog

KINDS = ("welcome", "leave", "boost")
KIND_LABELS = {
    "welcome": "Arrivée",
    "leave": "Départ",
    "boost": "Boost",
}


class WelcomeMessageModal(discord.ui.Modal, title="Modifier le message"):
    def __init__(self, panel: WelcomePanelView) -> None:
        super().__init__()
        self.panel = panel
        self.message_input = discord.ui.TextInput(
            label="Message",
            style=discord.TextStyle.paragraph,
            default=panel.message,
            max_length=1500,
        )
        self.add_item(self.message_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        self.panel.message = self.message_input.value.strip()
        await self.panel.refresh(interaction)


class WelcomePanelView(discord.ui.View):
    """Ephemeral card editor; selections are saved only with the save button."""

    def __init__(
        self,
        cog: WelcomeCog,
        guild: discord.Guild,
        owner_id: int,
        defaults: dict[str, str],
        *,
        kind: str = "welcome",
        template: str = "aurora",
        channel_id: int | None = None,
        message: str = "",
        enabled: bool = False,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.guild = guild
        self.owner_id = owner_id
        self.defaults = defaults
        self.kind = kind if kind in KINDS else "welcome"
        self.template = template if template in TEMPLATES else "aurora"
        self.channel_id = channel_id
        self.message = message or self.defaults[self.kind]
        self.enabled = enabled
        self._build()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "This editor belongs to another user.", ephemeral=True
            )
            return False
        return True

    def _build(self) -> None:
        self.clear_items()

        kind = discord.ui.Select(
            placeholder="Type de message",
            row=0,
            options=[
                discord.SelectOption(
                    label=KIND_LABELS[value],
                    value=value,
                    default=value == self.kind,
                )
                for value in KINDS
            ],
        )
        kind.callback = self._on_kind
        self.add_item(kind)

        template = discord.ui.Select(
            placeholder="Modèle de carte",
            row=1,
            options=[
                discord.SelectOption(
                    label=TEMPLATE_LABELS[value],
                    value=value,
                    default=value == self.template,
                )
                for value in TEMPLATES
            ],
        )
        template.callback = self._on_template
        self.add_item(template)

        channel = discord.ui.ChannelSelect(
            placeholder="Salon d'envoi",
            channel_types=[discord.ChannelType.text],
            row=2,
            default_values=(
                [discord.Object(id=self.channel_id)] if self.channel_id is not None else []
            ),
        )
        channel.callback = self._on_channel
        self.add_item(channel)

        edit = discord.ui.Button(
            label="Modifier le texte",
            emoji="✏️",
            style=discord.ButtonStyle.primary,
            row=3,
        )
        edit.callback = self._edit
        self.add_item(edit)

        preview = discord.ui.Button(
            label="Aperçu",
            emoji="👁️",
            style=discord.ButtonStyle.secondary,
            row=3,
        )
        preview.callback = self._preview
        self.add_item(preview)

        save = discord.ui.Button(
            label="Enregistrer",
            emoji="💾",
            style=discord.ButtonStyle.success,
            row=3,
        )
        save.callback = self._save
        self.add_item(save)

        disable = discord.ui.Button(
            label="Désactiver",
            emoji="🚫",
            style=discord.ButtonStyle.danger,
            row=3,
        )
        disable.callback = self._disable
        self.add_item(disable)

    def build_embed(self) -> discord.Embed:
        channel = f"<#{self.channel_id}>" if self.channel_id else "non configuré"
        result = embeds.info(
            "Éditeur de cartes",
            "Choisis le type, le modèle et le salon, puis modifie le texte. "
            "Rien n'est sauvegardé avant **Enregistrer**.",
        )
        result.add_field(name="Type", value=KIND_LABELS[self.kind], inline=True)
        result.add_field(name="Modèle", value=TEMPLATE_LABELS[self.template], inline=True)
        result.add_field(name="Salon", value=channel, inline=True)
        result.add_field(name="État", value="activé" if self.enabled else "désactivé", inline=True)
        result.add_field(
            name="Message",
            value=self.message[:1024] or "*vide*",
            inline=False,
        )
        return result

    async def refresh(self, interaction: discord.Interaction) -> None:
        try:
            if interaction.response.is_done():
                await interaction.edit_original_response(embed=self.build_embed(), view=self)
            else:
                await interaction.response.edit_message(embed=self.build_embed(), view=self)
        except discord.HTTPException:
            await interaction.followup.send(embed=self.build_embed(), view=self, ephemeral=True)

    async def _on_kind(self, interaction: discord.Interaction) -> None:
        select = next(
            item for item in self.children if isinstance(item, discord.ui.Select) and item.row == 0
        )
        self.kind = select.values[0]
        await self._load_kind()
        self._build()
        await self.refresh(interaction)

    async def _load_kind(self) -> None:
        if self.kind == "welcome":
            config = await self.cog.repo.get(self.guild.id)
        elif self.kind == "leave":
            config = await self.cog.repo.get_leave(self.guild.id)
        else:
            config = await self.cog.repo.get_boost(self.guild.id)
        if config is None:
            self.template = "aurora"
            self.channel_id = None
            self.message = self.defaults[self.kind]
            self.enabled = False
            return
        self.template = config.template if config.template in TEMPLATES else "aurora"
        self.channel_id = config.channel_id
        self.message = config.message
        self.enabled = config.enabled

    async def _on_template(self, interaction: discord.Interaction) -> None:
        select = next(
            item for item in self.children if isinstance(item, discord.ui.Select) and item.row == 1
        )
        self.template = select.values[0]
        await self.refresh(interaction)

    async def _on_channel(self, interaction: discord.Interaction) -> None:
        select = next(item for item in self.children if isinstance(item, discord.ui.ChannelSelect))
        self.channel_id = int(select.values[0].id)
        await self.refresh(interaction)

    async def _edit(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(WelcomeMessageModal(self))

    async def _preview(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        data = await self.cog.render_preview(
            self.guild,
            interaction.user,
            self.kind,
            self.template,
            self.message,
        )
        file = discord.File(BytesIO(data), filename=f"{self.kind}.png")
        embed = embeds.info("Aperçu", f"Modèle **{TEMPLATE_LABELS[self.template]}**.")
        embed.set_image(url=f"attachment://{self.kind}.png")
        await interaction.followup.send(embed=embed, file=file, ephemeral=True)

    async def _save(self, interaction: discord.Interaction) -> None:
        if self.channel_id is None:
            raise UserError("Choisis un salon avant d'enregistrer.")
        await interaction.response.defer(ephemeral=True)
        await self.cog.save_panel(
            self.guild.id,
            self.kind,
            self.channel_id,
            self.message,
            self.template,
        )
        self.enabled = True
        await self.refresh(interaction)

    async def _disable(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if not await self.cog.disable_panel(self.guild.id, self.kind):
            raise UserError("Aucun message n'est configuré pour ce type.")
        self.enabled = False
        await self.refresh(interaction)
