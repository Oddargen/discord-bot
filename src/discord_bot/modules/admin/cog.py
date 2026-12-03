"""Administration of modules and slash-command synchronisation."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from discord_bot.cog import ModuleCog
from discord_bot.errors import ModuleError, UserError
from discord_bot.ui import embeds
from discord_bot.utils.text import truncate

if TYPE_CHECKING:
    from discord_bot.bot import DiscordBot

logger = logging.getLogger(__name__)


async def owner_only(interaction: discord.Interaction) -> bool:
    if await interaction.client.is_owner(interaction.user):
        return True
    raise app_commands.CheckFailure("This command is reserved for the bot owner.")


async def module_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    available = getattr(interaction.client, "available_modules", {})
    names = sorted(available)
    return [
        app_commands.Choice(name=name, value=name) for name in names if current.lower() in name
    ][:25]


class AdminCog(ModuleCog):
    """Module and command management."""

    module_name = "admin"

    modules_group = app_commands.Group(
        name="module", description="Loads, unloads or reloads modules.", guild_only=True
    )

    @modules_group.command(name="list", description="Lists modules and their status.")
    @app_commands.check(owner_only)
    async def list_modules(self, interaction: discord.Interaction) -> None:
        lines: list[str] = []
        for name, info in sorted(self.bot.available_modules.items()):
            status = "✅" if name in self.bot.loaded_modules else "⏸️"
            lines.append(
                f"{status} `{name}` v{info.metadata.version} — {info.metadata.description}"
            )

        await interaction.response.send_message(
            embed=embeds.info("Modules", truncate("\n".join(lines), 4000)),
            ephemeral=True,
        )

    @modules_group.command(name="load", description="Loads a module at runtime.")
    @app_commands.autocomplete(name=module_autocomplete)
    @app_commands.check(owner_only)
    async def load(self, interaction: discord.Interaction, name: str) -> None:
        info = self.bot.available_modules.get(name)
        if info is None:
            raise UserError(f"Unknown module: `{name}`.")
        if name in self.bot.loaded_modules:
            raise UserError(f"Module `{name}` is already loaded.")

        try:
            await self.bot.load_module(info)
        except Exception as exc:
            logger.exception("Could not load module %s", name)
            raise UserError(f"Failed to load `{name}`: {exc}") from exc

        await self._sync_and_reply(interaction, f"Module `{name}` is loaded.")

    @modules_group.command(name="unload", description="Unloads a module at runtime.")
    @app_commands.autocomplete(name=module_autocomplete)
    @app_commands.check(owner_only)
    async def unload(self, interaction: discord.Interaction, name: str) -> None:
        if name not in self.bot.loaded_modules:
            raise UserError(f"Module `{name}` is not loaded.")
        try:
            await self.bot.unload_module(name)
        except ModuleError as exc:
            raise UserError(str(exc)) from exc

        await self._sync_and_reply(interaction, f"Module `{name}` is unloaded.")

    @modules_group.command(name="reload", description="Reloads a module at runtime.")
    @app_commands.autocomplete(name=module_autocomplete)
    @app_commands.check(owner_only)
    async def reload(self, interaction: discord.Interaction, name: str) -> None:
        if name not in self.bot.loaded_modules:
            raise UserError(f"Module `{name}` is not loaded.")
        try:
            await self.bot.reload_module(name)
        except Exception as exc:
            logger.exception("Could not reload module %s", name)
            raise UserError(f"Failed to reload `{name}`: {exc}") from exc

        await self._sync_and_reply(interaction, f"Module `{name}` is reloaded.")

    @app_commands.command(name="sync", description="Synchronises slash commands.")
    @app_commands.describe(guild_id="Target guild ID (empty = global or development guilds)")
    @app_commands.check(owner_only)
    @app_commands.guild_only()
    async def sync(self, interaction: discord.Interaction, guild_id: str | None = None) -> None:
        target: discord.Guild | None = None
        if guild_id:
            try:
                target = self.bot.get_guild(int(guild_id))
            except ValueError as exc:
                raise UserError("The guild ID is invalid.") from exc
            if target is None:
                raise UserError("I am not a member of this server.")

        await interaction.response.defer(ephemeral=True)
        count = await self.bot.sync_app_commands(guild=target)
        await interaction.followup.send(
            embed=embeds.success(
                "Synchronisation complete", f"**{count}** command(s) synchronised."
            ),
            ephemeral=True,
        )

    async def _sync_and_reply(self, interaction: discord.Interaction, message: str) -> None:
        if interaction.guild is not None:
            await self.bot.sync_app_commands(guild=interaction.guild)
        await interaction.response.send_message(
            embed=embeds.success("Module", message), ephemeral=True
        )


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(AdminCog(bot))
