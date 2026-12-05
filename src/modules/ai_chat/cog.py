"""Slash commands and message listener for AI chat."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.ai_chat.client import MODEL_PICKER_LIMIT, PollinationsClient
from modules.ai_chat.memory import MemoryStore, make_scope_key
from modules.ai_chat.processor import AIChatProcessor
from modules.ai_chat.reminders import ReminderService
from modules.ai_chat.tools import enabled_tool_definitions
from ui import embeds
from utils.text import truncate

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class ModelSelect(discord.ui.Select):
    def __init__(self, cog: AIChatCog, models: list[str], current: str) -> None:
        self.cog = cog
        options = [
            discord.SelectOption(
                label=model[:100],
                value=model,
                description="Modèle actuel" if model == current else "Disponible",
                default=model == current,
            )
            for model in models[:25]
        ]
        super().__init__(placeholder="Choisir un modèle…", options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        permissions = getattr(interaction.user, "guild_permissions", None)
        if interaction.guild is None or permissions is None or not permissions.manage_guild:
            await interaction.response.send_message(
                "You need Manage Server to change the model.", ephemeral=True
            )
            return
        model = self.values[0]
        await self.cog.settings.set(interaction.guild.id, "ai_chat_model", model)
        await interaction.response.edit_message(
            embed=embeds.info("AI model", f"Model set to `{model}`."),
            view=None,
        )


class ModelSelectView(discord.ui.View):
    def __init__(self, cog: AIChatCog, models: list[str], current: str) -> None:
        super().__init__(timeout=180)
        self.add_item(ModelSelect(cog, models, current))


class AIChatCog(ModuleCog):
    module_name = "ai_chat"

    ai = app_commands.Group(name="ai", description="Configure and use the AI chat.")
    memory = app_commands.Group(
        name="memory", description="Manage AI conversation memory.", parent=ai
    )
    knowledge = app_commands.Group(
        name="knowledge", description="Manage the server knowledge base.", parent=ai
    )

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.memory_store = MemoryStore(bot.db)
        self.client = PollinationsClient(bot.settings)
        self.processor = AIChatProcessor(bot, bot.settings, self.memory_store, self.client)
        self.reminders = ReminderService(bot, self.memory_store)

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()
        self.reminders.start()

    async def cog_unload(self) -> None:
        await self.reminders.stop()

    @staticmethod
    def _target_channel(interaction: discord.Interaction) -> discord.TextChannel | None:
        channel = interaction.channel
        if isinstance(channel, discord.Thread):
            return channel.parent
        return channel if isinstance(channel, discord.TextChannel) else None

    def _scope(self, interaction: discord.Interaction) -> str:
        target = self._target_channel(interaction)
        return make_scope_key(
            thread_id=interaction.channel.id
            if isinstance(interaction.channel, discord.Thread)
            else None,
            channel_id=target.id if target else None,
        )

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

    @ai.command(name="model", description="Choose or set the model used in this server.")
    @app_commands.describe(model="Optional model id; leave empty to open the picker")
    @app_commands.default_permissions(manage_guild=True)
    async def model_command(
        self, interaction: discord.Interaction, model: str | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        override = await self.settings.get(interaction.guild.id, "ai_chat_model")
        current = await self.client.model_for(interaction.guild.id, override)
        if model is None:
            models = await self.client.catalog(limit=MODEL_PICKER_LIMIT)
            if models and current and current not in models:
                models.insert(0, current)
            if not models:
                await interaction.response.send_message(
                    embed=embeds.info(
                        "AI model",
                        "No model catalogue is available. Set `POLLINATIONS_API_KEY` "
                        "or pass a model id explicitly.",
                    ),
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(
                embed=embeds.info(
                    "AI model",
                    f"Current model: `{current}`\nChoose another one below.",
                ),
                view=ModelSelectView(self, models, current),
                ephemeral=True,
            )
            return
        model = model.strip()
        if not model or len(model) > 100:
            raise UserError("The model id must be between 1 and 100 characters.")
        models = await self.client.catalog(limit=MODEL_PICKER_LIMIT)
        if models and model not in models:
            raise UserError(
                "Unknown model. Available: " + ", ".join(f"`{item}`" for item in models)
            )
        await self.settings.set(interaction.guild.id, "ai_chat_model", model)
        await interaction.response.send_message(f"Model set to `{model}`.", ephemeral=True)

    @model_command.autocomplete("model")
    async def model_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        models = await self.client.catalog(limit=MODEL_PICKER_LIMIT)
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
        knowledge_count = await self.memory_store.count_knowledge(interaction.guild.id)
        summary = await self.memory_store.latest_summary(interaction.guild.id, scope)
        override = await self.settings.get(interaction.guild.id, "ai_chat_model")
        model = await self.client.model_for(interaction.guild.id, override)
        tools = enabled_tool_definitions(self.bot.settings) if self.client.has_key else []
        lines = [
            f"Channel mode: **{mode or 'off'}**",
            f"Model: `{model}`",
            f"Memory turns here: **{count}**",
            f"Summary: **{'yes' if summary else 'no'}**",
            f"Knowledge entries: **{knowledge_count}**",
            f"Semantic memory: **{'on' if self.client.has_key else 'off (no key)'}**",
            f"Tools: **{len(tools)}**",
            f"Streaming: **{'on' if self.bot.settings.ai_chat_streaming else 'off'}**",
        ]
        await interaction.response.send_message(
            embed=embeds.info("AI status", "\n".join(lines)), ephemeral=True
        )

    @ai.command(name="summary", description="Summarize this conversation and save it.")
    async def summary_command(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        await interaction.response.defer(ephemeral=True)
        summary = await self.processor.summarize(self._scope(interaction), interaction.guild.id, 30)
        if summary is None:
            await interaction.followup.send("No conversation to summarize.", ephemeral=True)
            return
        await interaction.followup.send(
            embed=embeds.info("AI summary", truncate(summary, 1800)), ephemeral=True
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
            for item in enabled_tool_definitions(self.bot.settings)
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

    @memory.command(name="facts", description="List facts remembered about a user.")
    @app_commands.describe(user="User to inspect; defaults to you")
    async def memory_facts(
        self, interaction: discord.Interaction, user: discord.User | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target_user = user or interaction.user
        if target_user.id != interaction.user.id:
            permissions = getattr(interaction.user, "guild_permissions", None)
            if permissions is None or not permissions.manage_guild:
                raise UserError("You need Manage Server to inspect another user's facts.")
        facts = await self.memory_store.list_facts(interaction.guild.id, target_user.id)
        if not facts:
            await interaction.response.send_message(
                embed=embeds.info("AI facts", "No fact stored for this user."),
                ephemeral=True,
            )
            return
        lines = [f"`{fact.id}` {truncate(fact.fact, 140)}" for fact in facts]
        await interaction.response.send_message(
            embed=embeds.info(
                f"AI facts for {target_user.display_name}",
                truncate("\n".join(lines), 1900),
            ),
            ephemeral=True,
        )

    @memory.command(name="forgetfact", description="Delete one remembered fact by id.")
    @app_commands.describe(fact_id="Fact id shown by /ai memory facts")
    async def memory_forget_fact(
        self, interaction: discord.Interaction, fact_id: app_commands.Range[int, 1, 2_147_483_647]
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if not await self.memory_store.delete_fact(
            interaction.guild.id, interaction.user.id, fact_id
        ):
            raise UserError(f"No fact with id `{fact_id}`.")
        await interaction.response.send_message("Fact deleted.", ephemeral=True)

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

    @knowledge.command(name="scan", description="Index pinned messages and the channel topic.")
    @app_commands.describe(channel="Channel to scan; defaults to this channel")
    @app_commands.default_permissions(manage_guild=True)
    async def knowledge_scan(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        target = channel or self._target_channel(interaction)
        if target is None:
            raise UserError("Choose a text channel.")
        await interaction.response.defer(ephemeral=True)
        try:
            pins = (await target.pins())[:20]
        except Exception as exc:
            raise UserError(f"Could not read pinned messages: {exc}") from exc
        added = 0
        skipped = 0
        for message in pins:
            content = message.content.strip()
            if not content:
                continue
            embedding = await self.client.embeddings(content) if self.client.has_key else None
            if await self.memory_store.add_knowledge(
                interaction.guild.id,
                f"pinned:{target.id}",
                "Pinned message",
                content,
                embedding,
            ):
                added += 1
            else:
                skipped += 1
        topic = getattr(target, "topic", None)
        if topic:
            embedding = await self.client.embeddings(topic) if self.client.has_key else None
            if await self.memory_store.add_knowledge(
                interaction.guild.id,
                f"topic:{target.id}",
                f"#{target.name} topic",
                topic,
                embedding,
            ):
                added += 1
            else:
                skipped += 1
        await interaction.followup.send(
            f"Indexed **{added}** item(s); **{skipped}** already present.",
            ephemeral=True,
        )

    @knowledge.command(name="add", description="Add a FAQ or rule to the knowledge base.")
    @app_commands.describe(text="Knowledge text", title="Short title")
    @app_commands.default_permissions(manage_guild=True)
    async def knowledge_add(
        self,
        interaction: discord.Interaction,
        text: str,
        title: str = "Server knowledge",
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        text = text.strip()
        title = title.strip()
        if not text or len(text) > 4000:
            raise UserError("Knowledge text must be between 1 and 4,000 characters.")
        if not title or len(title) > 100:
            raise UserError("The title must be between 1 and 100 characters.")
        await interaction.response.defer(ephemeral=True)
        embedding = await self.client.embeddings(text) if self.client.has_key else None
        added = await self.memory_store.add_knowledge(
            interaction.guild.id, "manual", title, text, embedding
        )
        await interaction.followup.send(
            "Knowledge added." if added else "This knowledge is already present.",
            ephemeral=True,
        )

    @knowledge.command(name="list", description="List the server knowledge base.")
    async def knowledge_list(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        entries = await self.memory_store.list_knowledge(interaction.guild.id, 20)
        if not entries:
            await interaction.response.send_message(
                embed=embeds.info("AI knowledge", "The knowledge base is empty."),
                ephemeral=True,
            )
            return
        lines = [
            f"`{entry.id}` **{truncate(entry.title, 60)}** — {truncate(entry.content, 100)}"
            for entry in entries
        ]
        await interaction.response.send_message(
            embed=embeds.info(f"AI knowledge ({len(entries)})", truncate("\n".join(lines), 1900)),
            ephemeral=True,
        )

    @knowledge.command(name="forget", description="Delete one knowledge entry by id.")
    @app_commands.describe(knowledge_id="Entry id shown by /ai knowledge list")
    @app_commands.default_permissions(manage_guild=True)
    async def knowledge_forget(
        self,
        interaction: discord.Interaction,
        knowledge_id: app_commands.Range[int, 1, 2_147_483_647],
    ) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        if not await self.memory_store.delete_knowledge(interaction.guild.id, knowledge_id):
            raise UserError(f"No knowledge entry with id `{knowledge_id}`.")
        await interaction.response.send_message("Knowledge deleted.", ephemeral=True)

    @knowledge.command(name="clear", description="Clear the server knowledge base.")
    @app_commands.default_permissions(manage_guild=True)
    async def knowledge_clear(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            raise UserError("This command can only be used in a server.")
        removed = await self.memory_store.clear_knowledge(interaction.guild.id)
        await interaction.response.send_message(
            f"Deleted **{removed}** knowledge entry(ies).", ephemeral=True
        )

    @discord.ext.commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        await self.processor.handle_message(message)
