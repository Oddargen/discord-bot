"""Slash commands and message listener for AI chat."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.ai_chat.client import PollinationsClient
from modules.ai_chat.memory import MemoryStore, make_scope_key
from modules.ai_chat.processor import AIChatProcessor
from modules.ai_chat.tools import TOOL_DEFINITIONS
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class AIChatCog(ModuleCog):
    module_name = "ai_chat"

    ai = app_commands.Group(name="ai", description="Configure and use the AI chat.")
    memory = app_commands.Group(
        name="memory", description="Manage AI conversation memory.", parent=ai
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.memory_store = MemoryStore(bot.db)
        self.client = PollinationsClient(bot.settings)
        self.processor = AIChatProcessor(bot, bot.settings, self.memory_store, self.client)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

    @staticmethod
    def _target_channel(interaction: discord.Interaction) -> discord.TextChannel | None:
        channel = interaction.channel
        if isinstance(channel, discord.Thread):
            return channel.parent
        return channel if isinstance(channel, discord.TextChannel) else None

    @ai.command(name="channel", description="Enable or disable AI chat in a channel.")
    @app_commands.describe(action="normal, thread, off or list", channel="Target channel")
    @app_commands.choices(
        action=[
            app_commands.Choice(name="normal", value="normal"),
            app_commands.Choice(name="thread", value="thread"),
            app_commands.Choice(name="off", value="off"),
            app_commands.Choice(name="list", value="list"),
        ]
    )
    @app_commands.default_permissions(manage_guild=True)
    async def channel_command(
        self,
        interaction: discord.Interaction,
        action: str,
        channel: discord.TextChannel | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if action == "list":
            modes = await self.memory_store.list_channels(interaction.guild.id)
            if not modes:
                await interaction.response.send_message(
                    embed=embeds.info("AI channels", "No AI channel configured."), ephemeral=True
                )
                return
            lines = [f"<#{channel_id}> — **{mode}**" for channel_id, mode in modes.items()]
            await interaction.response.send_message(
                embed=embeds.info("AI channels", "\n".join(lines)), ephemeral=True
            )
            return
        target = channel or self._target_channel(interaction)
        if target is None:
            raise UserError("Choose a text channel.")
        if action == "off":
            removed = await self.memory_store.remove_channel(interaction.guild.id, target.id)
            message = (
                f"AI chat disabled in {target.mention}."
                if removed
                else "This channel was not configured."
            )
            await interaction.response.send_message(message, ephemeral=True)
            return
        await self.memory_store.set_channel_mode(interaction.guild.id, target.id, action)
        await interaction.response.send_message(
            f"AI chat mode in {target.mention} set to **{action}**.", ephemeral=True
        )

    @ai.command(name="model", description="Show or set the model used in this server.")
    @app_commands.describe(model="Model id; leave empty to show the current one")
    @app_commands.default_permissions(manage_guild=True)
    async def model_command(
        self, interaction: discord.Interaction, model: str | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if model is None:
            override = await self.settings.get(interaction.guild.id, "ai_chat_model")
            current = await self.client.model_for(interaction.guild.id, override)
            await interaction.response.send_message(f"Current model: `{current}`", ephemeral=True)
            return
        model = model.strip()
        if not model or len(model) > 100:
            raise UserError("The model id must be between 1 and 100 characters.")
        await self.settings.set(interaction.guild.id, "ai_chat_model", model)
        await interaction.response.send_message(f"Model set to `{model}`.", ephemeral=True)

    @model_command.autocomplete("model")
    async def model_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        models = await self.client.catalog()
        needle = current.casefold()
        return [
            app_commands.Choice(name=model[:100], value=model)
            for model in models
            if needle in model.casefold()
        ][:25]

    @ai.command(name="persona", description="Show or set the server AI persona.")
    @app_commands.describe(text="New system prompt; leave empty to show the current one")
    @app_commands.default_permissions(manage_guild=True)
    async def persona_command(
        self, interaction: discord.Interaction, text: str | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if text is None:
            current = await self.settings.get(interaction.guild.id, "ai_chat_persona")
            await interaction.response.send_message(
                embed=embeds.info("AI persona", truncate(current or "Default persona", 1800)),
                ephemeral=True,
            )
            return
        text = text.strip()
        if not text or len(text) > 1500:
            raise UserError("The persona must be between 1 and 1,500 characters.")
        await self.settings.set(interaction.guild.id, "ai_chat_persona", text)
        await interaction.response.send_message("Persona updated.", ephemeral=True)

    @ai.command(name="status", description="Show the AI chat status for this channel.")
    async def status_command(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = self._target_channel(interaction)
        mode = await self.memory_store.get_channel_mode(
            interaction.guild.id, target.id if target else None
        )
        scope = make_scope_key(
            thread_id=interaction.channel.id
            if isinstance(interaction.channel, discord.Thread)
            else None,
            channel_id=target.id if target else None,
        )
        count = await self.memory_store.count_turns(scope)
        override = await self.settings.get(interaction.guild.id, "ai_chat_model")
        model = await self.client.model_for(interaction.guild.id, override)
        lines = [
            f"Channel mode: **{mode or 'off'}**",
            f"Model: `{model}`",
            f"Memory turns here: **{count}**",
            f"Semantic memory: **{'on' if self.client.has_key else 'off (no key)'}**",
            f"Tools: **{len(TOOL_DEFINITIONS) if self.client.has_key else 0}**",
        ]
        await interaction.response.send_message(
            embed=embeds.info("AI status", "\n".join(lines)), ephemeral=True
        )

    async def _clear_current(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = self._target_channel(interaction)
        scope = make_scope_key(
            thread_id=interaction.channel.id
            if isinstance(interaction.channel, discord.Thread)
            else None,
            channel_id=target.id if target else None,
        )
        removed = await self.memory_store.clear_scope(scope)
        facts = await self.memory_store.clear_facts(interaction.guild.id, interaction.user.id)
        await interaction.response.send_message(
            f"Cleared **{removed}** turn(s) and **{facts}** fact(s).", ephemeral=True
        )

    @ai.command(name="reset", description="Clear the AI memory for this channel or thread.")
    @app_commands.default_permissions(manage_guild=True)
    async def reset_command(self, interaction: discord.Interaction) -> None:
        await self._clear_current(interaction)

    @ai.command(name="tools", description="List the tools available to the AI.")
    async def tools_command(self, interaction: discord.Interaction) -> None:
        lines = [
            f"`{item['function']['name']}` — {item['function']['description']}"
            for item in TOOL_DEFINITIONS
        ]
        await interaction.response.send_message(
            embed=embeds.info("AI tools", "\n".join(lines)), ephemeral=True
        )

    @memory.command(name="list", description="Show recent AI turns in this channel.")
    @app_commands.describe(limit="Number of turns", user="Only show this user")
    async def memory_list(
        self,
        interaction: discord.Interaction,
        limit: app_commands.Range[int, 1, 20] = 10,
        user: discord.User | None = None,
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = self._target_channel(interaction)
        scope = make_scope_key(
            thread_id=interaction.channel.id
            if isinstance(interaction.channel, discord.Thread)
            else None,
            channel_id=target.id if target else None,
        )
        turns = await self.memory_store.recent_turns(scope, limit)
        if user is not None:
            turns = [turn for turn in turns if turn.user_id == user.id]
        if not turns:
            await interaction.response.send_message(
                embed=embeds.info("AI memory", "No turns in this conversation."), ephemeral=True
            )
            return
        lines = [
            f"`{turn.turn_id[:8]}` {turn.user_name}: {truncate(turn.user_content, 100)}"
            for turn in turns
        ]
        await interaction.response.send_message(
            embed=embeds.info("AI memory", truncate("\n".join(lines), 1900)), ephemeral=True
        )

    @memory.command(name="clear", description="Clear the AI memory for this channel or thread.")
    @app_commands.default_permissions(manage_guild=True)
    async def memory_clear(self, interaction: discord.Interaction) -> None:
        await self._clear_current(interaction)

    @memory.command(name="forget", description="Delete one AI turn by id.")
    @app_commands.describe(turn_id="Turn id shown by /ai memory list")
    @app_commands.default_permissions(manage_guild=True)
    async def memory_forget(self, interaction: discord.Interaction, turn_id: str) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = self._target_channel(interaction)
        scope = make_scope_key(
            thread_id=interaction.channel.id
            if isinstance(interaction.channel, discord.Thread)
            else None,
            channel_id=target.id if target else None,
        )
        if not await self.memory_store.forget_turn(
            turn_id.strip(), guild_id=interaction.guild.id, scope_key=scope
        ):
            raise UserError(f"No AI turn with id `{turn_id}`.")
        await interaction.response.send_message("Turn deleted.", ephemeral=True)

    @discord.ext.commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        await self.processor.handle_message(message)
