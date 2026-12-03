"""Server tags: reusable snippets managed with slash commands."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from discord_bot.cog import ModuleCog
from discord_bot.errors import UserError
from discord_bot.modules.tags.repository import TagRepository
from discord_bot.ui import embeds
from discord_bot.utils.text import truncate

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

TAG_NAME_PATTERN = re.compile(r"^[a-z0-9_-]{1,32}$")


async def tag_name_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    if interaction.guild_id is None:
        return []
    database = getattr(interaction.client, "db", None)
    if database is None:
        return []
    names = await TagRepository(database).search_names(interaction.guild_id, current)
    return [app_commands.Choice(name=name, value=name) for name in names]


class TagsCog(ModuleCog):
    """Per-server reusable snippets."""

    module_name = "tags"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.repo = TagRepository(bot.db)

    tag = app_commands.Group(name="tag", description="Reusable server snippets.", guild_only=True)

    @staticmethod
    def _normalize_name(raw: str) -> str:
        name = raw.strip().lower()
        if not TAG_NAME_PATTERN.fullmatch(name):
            raise UserError(
                "Invalid name: 1 to 32 characters, lowercase letters, digits, `-` or `_`."
            )
        return name

    @tag.command(name="create", description="Creates a snippet.")
    @app_commands.describe(name="Snippet name", content="Content sent by /tag get")
    async def create(
        self,
        interaction: discord.Interaction,
        name: str,
        content: app_commands.Range[str, 1, 1900],
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        normalized = self._normalize_name(name)
        created = await self.repo.create(
            interaction.guild_id, normalized, content, interaction.user.id
        )
        if not created:
            raise UserError(f"Snippet `{normalized}` already exists.")
        await interaction.response.send_message(
            embed=embeds.success("Snippet created", f"Use `/tag get {normalized}` to display it."),
            ephemeral=True,
        )

    @tag.command(name="get", description="Displays a snippet.")
    @app_commands.autocomplete(name=tag_name_autocomplete)
    async def get(self, interaction: discord.Interaction, name: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        tag = await self.repo.get(interaction.guild_id, name.strip().lower())
        if tag is None:
            raise UserError(f"No snippet named `{name}`.")
        await self.repo.increment_uses(interaction.guild_id, tag.name)
        await interaction.response.send_message(
            tag.content, allowed_mentions=discord.AllowedMentions.none()
        )

    @tag.command(name="list", description="Lists the server snippets.")
    async def list_tags(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        tags = await self.repo.list_tags(interaction.guild_id)
        if not tags:
            await interaction.response.send_message(
                embed=embeds.info("Snippets", "No snippets yet. Create one with `/tag create`."),
                ephemeral=True,
            )
            return

        lines = [f"`{tag.name}` — {tag.uses} use(s)" for tag in tags]
        await interaction.response.send_message(
            embed=embeds.info(f"Snippets ({len(tags)})", truncate("\n".join(lines), 4000)),
            ephemeral=True,
        )

    @tag.command(name="info", description="Shows details about a snippet.")
    @app_commands.autocomplete(name=tag_name_autocomplete)
    async def info(self, interaction: discord.Interaction, name: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        tag = await self.repo.get(interaction.guild_id, name.strip().lower())
        if tag is None:
            raise UserError(f"No snippet named `{name}`.")

        result = embeds.info(f"Snippet {tag.name}", truncate(tag.content, 1000))
        result.add_field(name="Created by", value=f"<@{tag.owner_id}>", inline=True)
        result.add_field(name="Uses", value=str(tag.uses), inline=True)
        result.add_field(
            name="Created on", value=discord.utils.format_dt(tag.created_at, "d"), inline=True
        )
        await interaction.response.send_message(embed=result, ephemeral=True)

    @tag.command(name="delete", description="Deletes a snippet.")
    @app_commands.autocomplete(name=tag_name_autocomplete)
    async def delete(self, interaction: discord.Interaction, name: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        tag = await self.repo.get(interaction.guild_id, name.strip().lower())
        if tag is None:
            raise UserError(f"No snippet named `{name}`.")

        is_moderator = (
            isinstance(interaction.user, discord.Member)
            and interaction.user.guild_permissions.manage_messages
        )
        if tag.owner_id != interaction.user.id and not is_moderator:
            raise UserError("Only the snippet owner or a moderator can delete it.")

        await self.repo.delete(interaction.guild_id, tag.name)
        await interaction.response.send_message(
            embed=embeds.success("Snippet deleted", f"`{tag.name}` has been deleted."),
            ephemeral=True,
        )


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(TagsCog(bot))
