"""Per-server custom commands and automatic message responders."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.custom.repository import CustomRepository, matches
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
MATCH_TYPES = {"exact", "contains", "startswith"}


class CustomCog(ModuleCog):
    module_name = "custom"
    customcommand = app_commands.Group(
        name="customcommand",
        description="Create per-server custom commands.",
        guild_only=True,
    )
    autoresponder = app_commands.Group(
        name="autoresponder",
        description="Reply automatically to matching messages.",
        guild_only=True,
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.repo = CustomRepository(bot.db)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @customcommand.command(name="add", description="Create a custom command.")
    @app_commands.describe(
        name="Command name without the prefix (letters, digits, _ and -)",
        response="Response text; {user}, {name}, {server} and {channel} are available",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def command_add(self, interaction: discord.Interaction, name: str, response: str) -> None:
        guild = interaction.guild
        if guild is None:
            return
        name = name.strip().lower().lstrip("!")
        if not NAME_RE.fullmatch(name):
            raise UserError("Use 1-32 letters, digits, underscores or dashes for the name.")
        response = response.strip()
        if not response or len(response) > 2000:
            raise UserError("The response must be between 1 and 2000 characters.")
        added = await self.repo.add_command(guild.id, name, response, interaction.user.id)
        if not added:
            raise UserError(f"A custom command named `{name}` already exists.")
        prefix = await self._prefix(guild.id)
        await interaction.response.send_message(
            f"Custom command `{prefix}{name}` created.", ephemeral=True
        )

    @customcommand.command(name="remove", description="Delete a custom command.")
    @app_commands.describe(name="Command name without the prefix")
    @app_commands.default_permissions(manage_guild=True)
    async def command_remove(self, interaction: discord.Interaction, name: str) -> None:
        guild = interaction.guild
        if guild is None:
            return
        name = name.strip().lower().lstrip("!")
        if not await self.repo.remove_command(guild.id, name):
            raise UserError(f"No custom command named `{name}`.")
        await interaction.response.send_message(f"Custom command `{name}` deleted.", ephemeral=True)

    @customcommand.command(name="list", description="List the custom commands.")
    @app_commands.default_permissions(manage_guild=True)
    async def command_list(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        commands = await self.repo.list_commands(guild.id)
        prefix = await self._prefix(guild.id)
        if not commands:
            await interaction.response.send_message(
                embed=embeds.info("Custom commands", "No custom commands configured."),
                ephemeral=True,
            )
            return
        lines = [
            f"`{prefix}{command.name}` — {truncate(command.response, 90)}" for command in commands
        ]
        await interaction.response.send_message(
            embed=embeds.info("Custom commands", "\n".join(lines)),
            ephemeral=True,
        )

    @customcommand.command(name="prefix", description="Change the custom command prefix.")
    @app_commands.describe(prefix="New prefix, for example ! or ?")
    @app_commands.default_permissions(manage_guild=True)
    async def command_prefix(self, interaction: discord.Interaction, prefix: str) -> None:
        guild = interaction.guild
        if guild is None:
            return
        prefix = prefix.strip()
        if not prefix or len(prefix) > 5 or any(char.isspace() for char in prefix):
            raise UserError("The prefix must be 1-5 characters with no spaces.")
        await self.settings.set(guild.id, "custom_prefix", prefix)
        await interaction.response.send_message(
            f"Custom command prefix set to `{prefix}`.", ephemeral=True
        )

    @autoresponder.command(name="add", description="Add an automatic response.")
    @app_commands.describe(
        trigger="Text to look for",
        response="Response text; {user}, {name}, {server} and {channel} are available",
        match="exact, contains or startswith",
    )
    @app_commands.default_permissions(manage_guild=True)
    async def autoresponder_add(
        self,
        interaction: discord.Interaction,
        trigger: str,
        response: str,
        match: str = "contains",
    ) -> None:
        guild = interaction.guild
        if guild is None:
            return
        trigger = trigger.strip()
        response = response.strip()
        match = match.strip().lower()
        if not trigger or len(trigger) > 200:
            raise UserError("The trigger must be between 1 and 200 characters.")
        if not response or len(response) > 2000:
            raise UserError("The response must be between 1 and 2000 characters.")
        if match not in MATCH_TYPES:
            raise UserError("Match must be `exact`, `contains` or `startswith`.")
        rule_id = await self.repo.add_autoresponder(
            guild.id, trigger, match, response, interaction.user.id
        )
        await interaction.response.send_message(
            f"Autoresponder `#{rule_id}` created for `{trigger}` ({match}).",
            ephemeral=True,
        )

    @autoresponder.command(name="remove", description="Delete an automatic response.")
    @app_commands.describe(rule_id="ID shown by /autoresponder list")
    @app_commands.default_permissions(manage_guild=True)
    async def autoresponder_remove(self, interaction: discord.Interaction, rule_id: int) -> None:
        guild = interaction.guild
        if guild is None:
            return
        if not await self.repo.remove_autoresponder(guild.id, rule_id):
            raise UserError(f"No autoresponder with ID `{rule_id}`.")
        await interaction.response.send_message(
            f"Autoresponder `#{rule_id}` deleted.", ephemeral=True
        )

    @autoresponder.command(name="list", description="List the automatic responses.")
    @app_commands.default_permissions(manage_guild=True)
    async def autoresponder_list(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        rules = await self.repo.list_autoresponders(guild.id)
        if not rules:
            await interaction.response.send_message(
                embed=embeds.info("Autoresponders", "No autoresponders configured."),
                ephemeral=True,
            )
            return
        lines = [
            f"`#{rule.id}` `{rule.match_type}` **{rule.trigger}** — {truncate(rule.response, 90)}"
            for rule in rules
        ]
        await interaction.response.send_message(
            embed=embeds.info("Autoresponders", "\n".join(lines)),
            ephemeral=True,
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        content = message.content.strip()
        if not content:
            return
        prefix = await self._prefix(message.guild.id)
        if content.startswith(prefix):
            name = content[len(prefix) :].strip().split(maxsplit=1)
            if name:
                command = await self.repo.get_command(message.guild.id, name[0].lower())
                if command is not None:
                    logger.info(
                        "Custom command matched guild=%s user=%s name=%s",
                        message.guild.id,
                        message.author.id,
                        name[0].lower(),
                    )
                    await self._reply(message, command.response)
                    return
        for rule in await self.repo.list_autoresponders(message.guild.id):
            if rule.enabled and matches(rule.match_type, rule.trigger, content):
                logger.info(
                    "Autoresponder matched guild=%s user=%s rule=%s match=%s",
                    message.guild.id,
                    message.author.id,
                    rule.id,
                    rule.match_type,
                )
                await self._reply(message, rule.response)
                return

    async def _prefix(self, guild_id: int) -> str:
        return await self.settings.get(guild_id, "custom_prefix", "!") or "!"

    async def _reply(self, message: discord.Message, template: str) -> None:
        response = (
            template.replace("{user}", message.author.mention)
            .replace("{name}", message.author.display_name)
            .replace("{server}", message.guild.name if message.guild else "")
            .replace("{channel}", message.channel.mention)
        )
        try:
            await message.channel.send(
                response[:2000],
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except discord.HTTPException:
            logger.warning(
                "Cannot send custom response guild=%s channel=%s user=%s",
                message.guild.id if message.guild else "dm",
                message.channel.id,
                message.author.id,
                exc_info=True,
            )
