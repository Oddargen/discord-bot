"""The bot itself: module loading, command sync and lifecycle."""

from __future__ import annotations

import logging
import time

import discord
from discord.ext import commands

from config import Settings
from database import Database
from errors import ModuleError
from guild_settings import GuildSettings
from handlers import handle_app_command_error
from log_setup import (
    CONSOLE_WEBHOOK_KEY,
    GLOBAL_SETTINGS_GUILD_ID,
    set_webhook_url,
    validate_webhook_url,
)
from registry import ModuleInfo, discover_modules, select_modules

logger = logging.getLogger(__name__)


class DiscordBot(commands.Bot):
    """A discord.py bot whose features live in independently loadable modules."""

    def __init__(
        self,
        settings: Settings,
        *,
        intents: discord.Intents | None = None,
        database: Database | None = None,
    ) -> None:
        if intents is None:
            intents = discord.Intents.default()
            intents.message_content = True

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            owner_ids=set(settings.owner_ids) or None,
            case_insensitive=True,
            # Keep the process small enough for 256 MB free hosts; member data is fetched on demand.
            member_cache_flags=discord.MemberCacheFlags.none(),
            chunk_guilds_at_startup=False,
            max_messages=100,
        )
        self.settings = settings
        self.db = database or Database(settings.database_path)
        self.started_at = discord.utils.utcnow()
        self.available_modules: dict[str, ModuleInfo] = {}
        self.loaded_modules: dict[str, ModuleInfo] = {}
        self._command_starts: dict[int, float] = {}
        self.tree.on_error = handle_app_command_error

    async def setup_hook(self) -> None:
        await self.db.connect()
        logger.info("Database ready at %s", self.settings.database_path)
        await self._load_console_webhook()

        discovered = discover_modules()
        self.available_modules = {info.name: info for info in discovered}
        selected = select_modules(
            discovered,
            enabled=self.settings.enabled_modules,
            disabled=self.settings.disabled_modules,
        )
        logger.info("Loading %d module(s) from %d available", len(selected), len(discovered))
        for info in selected:
            await self.load_module(info)

        skipped = sorted(set(self.available_modules) - {info.name for info in selected})
        if skipped:
            logger.info("Modules not loaded: %s", ", ".join(skipped))
        logger.info("Startup complete with %d module(s)", len(self.loaded_modules))

        if self.settings.sync_commands:
            await self.sync_app_commands()

    async def _load_console_webhook(self) -> None:
        settings = GuildSettings(self.db)
        await settings.ensure_schema()
        stored = await settings.get(GLOBAL_SETTINGS_GUILD_ID, CONSOLE_WEBHOOK_KEY)
        if stored is None:
            return
        if not validate_webhook_url(stored):
            logger.warning("Stored console webhook URL is invalid; ignoring it")
            return
        try:
            set_webhook_url(stored)
        except ValueError:
            logger.warning("Could not enable the stored console webhook", exc_info=True)
            return
        logger.info("Console log webhook loaded from the database")

    async def load_module(self, info: ModuleInfo) -> None:
        if info.name in self.loaded_modules:
            return
        logger.debug("Loading module %s from %s", info.name, info.extension)
        await self.load_extension(info.extension)
        self.loaded_modules[info.name] = info
        logger.info("Loaded module %s v%s", info.name, info.metadata.version)

    async def unload_module(self, name: str) -> None:
        info = self.loaded_modules.get(name)
        if info is None:
            raise ModuleError(f"Module '{name}' is not loaded.")
        await self.unload_extension(info.extension)
        del self.loaded_modules[name]
        logger.info("Unloaded module %s", name)

    async def reload_module(self, name: str) -> None:
        info = self.loaded_modules.get(name)
        if info is None:
            raise ModuleError(f"Module '{name}' is not loaded.")
        await self.reload_extension(info.extension)
        logger.info("Reloaded module %s", name)

    async def sync_app_commands(self, guild: discord.Guild | None = None) -> int:
        """Publish slash commands, either globally, to configured dev guilds or to one guild."""
        if guild is not None:
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info("Synced %d command(s) to guild %s", len(synced), guild.id)
            return len(synced)

        if self.settings.guild_ids:
            total = 0
            for guild_id in self.settings.guild_ids:
                target = discord.Object(id=guild_id)
                self.tree.copy_global_to(guild=target)
                synced = await self.tree.sync(guild=target)
                total += len(synced)
                logger.info("Synced %d command(s) to guild %s", len(synced), guild_id)
            return total

        synced = await self.tree.sync()
        logger.info("Synced %d global command(s)", len(synced))
        return len(synced)

    async def on_ready(self) -> None:
        if self.settings.bot_activity:
            await self.change_presence(activity=discord.Game(name=self.settings.bot_activity))
        user = self.user
        logger.info(
            "Connected as %s (%s) in %d guild(s)",
            user,
            user.id if user else "unknown",
            len(self.guilds),
        )
        logger.info(
            "Guilds: %s",
            ", ".join(f"{guild.name} ({guild.id})" for guild in self.guilds) or "none",
        )

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        context = self._interaction_context(interaction)
        if interaction.type is discord.InteractionType.application_command:
            name = (
                interaction.command.qualified_name
                if interaction.command is not None
                else str((interaction.data or {}).get("name") or "unknown")
            )
            self._command_starts[interaction.id] = time.monotonic()
            logger.info("Command start /%s %s", name, context)
            options = (interaction.data or {}).get("options")
            if options:
                logger.debug("Command options /%s: %s", name, options)
        elif interaction.type is discord.InteractionType.component:
            logger.debug(
                "Component interaction custom_id=%s %s",
                (interaction.data or {}).get("custom_id"),
                context,
            )
        elif interaction.type is discord.InteractionType.modal_submit:
            logger.debug(
                "Modal submit custom_id=%s %s",
                (interaction.data or {}).get("custom_id"),
                context,
            )

    async def on_app_command_completion(
        self, interaction: discord.Interaction, command: discord.app_commands.Command
    ) -> None:
        started = self._command_starts.pop(interaction.id, None)
        elapsed = f"{(time.monotonic() - started) * 1000:.0f}ms" if started else "unknown"
        logger.info(
            "Command ok /%s duration=%s %s",
            command.qualified_name,
            elapsed,
            self._interaction_context(interaction),
        )

    async def on_guild_join(self, guild: discord.Guild) -> None:
        logger.info(
            "Joined guild %s (%s) with %d member(s)",
            guild.name,
            guild.id,
            guild.member_count or 0,
        )

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        logger.info("Removed from guild %s (%s)", guild.name, guild.id)

    @staticmethod
    def _interaction_context(interaction: discord.Interaction) -> str:
        guild = interaction.guild
        channel = interaction.channel
        return (
            f"user={interaction.user} ({interaction.user.id}) "
            f"guild={guild.id if guild else 'dm'} "
            f"channel={channel.id if channel else 'none'}"
        )

    async def on_error(self, event_method: str, /, *args: object, **kwargs: object) -> None:
        logger.error(
            "Unhandled error in event %s (%d arg(s))",
            event_method,
            len(args),
            exc_info=True,
        )

    async def close(self) -> None:
        try:
            await super().close()
        finally:
            await self.db.close()
            logger.info("Bot stopped")
