"""Create and post custom embeds."""

from __future__ import annotations

import discord
from discord import app_commands

from cog import ModuleCog
from ui import embeds


class EmbedModal(discord.ui.Modal, title="Create an embed"):
    def __init__(self, channel: discord.TextChannel) -> None:
        super().__init__()
        self.channel = channel
        self.title_input = discord.ui.TextInput(label="Title", max_length=256)
        self.description_input = discord.ui.TextInput(
            label="Description",
            style=discord.TextStyle.paragraph,
            max_length=4000,
        )
        self.color_input = discord.ui.TextInput(
            label="Color (hex, optional)",
            required=False,
            max_length=7,
        )
        self.add_item(self.title_input)
        self.add_item(self.description_input)
        self.add_item(self.color_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        raw = self.color_input.value.strip().lstrip("#")
        color = embeds.COLOR_INFO
        if raw:
            try:
                color = int(raw, 16)
            except ValueError:
                await interaction.response.send_message(
                    "Color must be a hex value such as `5865F2`.", ephemeral=True
                )
                return
            if not 0 <= color <= 0xFFFFFF:
                await interaction.response.send_message(
                    "Color must be between `000000` and `FFFFFF`.", ephemeral=True
                )
                return
        result = discord.Embed(
            title=self.title_input.value,
            description=self.description_input.value,
            color=color,
        )
        try:
            await self.channel.send(embed=result)
        except discord.HTTPException:
            await interaction.response.send_message(
                "Could not send the embed in that channel.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=embeds.success("Embed sent", f"Posted in {self.channel.mention}."),
            ephemeral=True,
        )


class EmbedCog(ModuleCog):
    module_name = "extras"

    embed = app_commands.Group(
        name="embed",
        description="Create and post embeds.",
        guild_only=True,
    )

    @embed.command(name="create", description="Create and post an embed.")
    @app_commands.describe(channel="Channel where the embed is posted")
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.has_permissions(manage_messages=True)
    async def create(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await interaction.response.send_modal(EmbedModal(channel))
