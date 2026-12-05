"""Informational commands and help."""

from __future__ import annotations

import platform
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from ui import embeds
from utils.text import truncate
from utils.time import format_duration
from version import __version__

if TYPE_CHECKING:
    from bot import DiscordBot


class MetaCog(ModuleCog):
    """Bot information and help."""

    module_name = "meta"

    @app_commands.command(name="ping", description="Shows the bot latency.")
    @app_commands.guild_only()
    async def ping(self, interaction: discord.Interaction) -> None:
        latency = round(self.bot.latency * 1000)
        await interaction.response.send_message(
            embed=embeds.info("Pong!", f"WebSocket latency: **{latency} ms**"),
            ephemeral=True,
        )

    @app_commands.command(name="uptime", description="How long has the bot been online?")
    @app_commands.guild_only()
    async def uptime(self, interaction: discord.Interaction) -> None:
        delta = discord.utils.utcnow() - self.bot.started_at
        await interaction.response.send_message(
            embed=embeds.info(
                "Online for",
                f"{discord.utils.format_dt(self.bot.started_at, 'R')} "
                f"(**{format_duration(delta)}**)",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="about", description="Technical information about the bot.")
    @app_commands.guild_only()
    async def about(self, interaction: discord.Interaction) -> None:
        result = embeds.info(
            "About",
            "Modular Discord bot: every feature is an independent module.",
        )
        result.add_field(name="Version", value=__version__, inline=True)
        result.add_field(name="discord.py", value=discord.__version__, inline=True)
        result.add_field(name="Python", value=platform.python_version(), inline=True)
        result.add_field(
            name="Loaded modules", value=str(len(self.bot.loaded_modules)), inline=True
        )
        result.add_field(name="Servers", value=str(len(self.bot.guilds)), inline=True)
        result.add_field(name="Latency", value=f"{round(self.bot.latency * 1000)} ms", inline=True)
        if self.bot.user is not None:
            result.set_thumbnail(url=self.bot.user.display_avatar.url)
        await interaction.response.send_message(embed=result, ephemeral=True)

    @app_commands.command(name="help", description="Lists commands grouped by module.")
    @app_commands.guild_only()
    async def help_command(self, interaction: discord.Interaction) -> None:
        commands_by_module: dict[str, list[app_commands.Command]] = {}
        for cog in self.bot.cogs.values():
            module_name = getattr(cog, "module_name", "")
            if module_name:
                commands_by_module.setdefault(module_name, []).extend(cog.get_app_commands())

        result = embeds.info("Help", "Available commands, grouped by module.")
        for module_name in sorted(commands_by_module):
            lines: list[str] = []

            def add_command(lines: list[str], command: app_commands.Command) -> None:
                lines.append(f"`/{command.qualified_name}` — {command.description}")
                if isinstance(command, app_commands.Group):
                    for child in sorted(command.commands, key=lambda item: item.qualified_name):
                        add_command(lines, child)

            for command in sorted(
                commands_by_module[module_name], key=lambda item: item.qualified_name
            ):
                add_command(lines, command)

            module_info = self.bot.available_modules.get(module_name)
            label = (
                f"{module_name} — {module_info.metadata.description}"
                if module_info
                else module_name
            )
            result.add_field(name=label, value=truncate("\n".join(lines), 1024), inline=False)

        await interaction.response.send_message(embed=result, ephemeral=True)


async def setup(bot: DiscordBot) -> None:
    await bot.add_cog(MetaCog(bot))
