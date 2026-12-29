"""GitHub feed: receive repository webhooks and post them to a channel."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord import app_commands
from discord.ext import tasks

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.github.formatter import format_event
from modules.github.publisher import GitHubPublisher
from modules.github.queue import FAILED, PENDING, GitHubDeliveryRepository
from modules.github.repository import GitHubSeenRepository
from modules.github.service import GitHubWebhookService
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

REPO_PATTERN = re.compile(r"^[\w.-]+/[\w.-]+$")
POLL_MINUTES = 5
FLUSH_SECONDS = 5
PRUNE_EVERY = 720  # one hour at FLUSH_SECONDS


class GitHubCog(ModuleCog):
    module_name = "github"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.seen = GitHubSeenRepository(bot.db)
        self.queue = GitHubDeliveryRepository(bot.db)
        self.webhook = GitHubWebhookService(self.queue, bot.settings)
        self.publisher = GitHubPublisher(self.queue, self._resolve_channel)
        self.session: aiohttp.ClientSession | None = None
        self._etags: dict[tuple[int, str], str] = {}
        self._receiver_active = False
        self._flushes = 0

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()
        if self.webhook.enabled:
            listening = await self.webhook.start()
            self._receiver_active = listening > 0
            if listening < len(self.webhook.urls):
                logger.error(
                    "Only %d of %d GitHub webhook ports could be bound; check the logs",
                    listening,
                    len(self.webhook.urls),
                )
        if not self._receiver_active:
            logger.info("GitHub feed uses polling every %d minutes", POLL_MINUTES)
            self.poll.start()
        self.flush.start()

    async def cog_unload(self) -> None:
        for loop in (self.flush, self.poll):
            loop.cancel()
        for loop in (self.flush, self.poll):
            task = loop.get_task() if loop.is_running() else None
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        await self.webhook.stop()
        if self.session is not None:
            await self.session.close()
            self.session = None

    github = app_commands.Group(
        name="github",
        description="Configure the GitHub feed.",
        guild_only=True,
    )

    @github.command(name="channel", description="Set the GitHub notification channel.")
    @app_commands.default_permissions(manage_guild=True)
    async def set_channel(
        self, interaction: discord.Interaction, channel: discord.TextChannel
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        await self.settings.set(interaction.guild_id, "github_channel_id", channel.id)
        await interaction.response.send_message(
            embed=embeds.success(
                "GitHub channel set", f"Events will be posted in {channel.mention}."
            ),
            ephemeral=True,
        )

    @github.command(name="add", description="Track a repository.")
    @app_commands.describe(repo="Repository in owner/repo format")
    @app_commands.default_permissions(manage_guild=True)
    async def add(self, interaction: discord.Interaction, repo: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        normalized = repo.strip()
        if not REPO_PATTERN.fullmatch(normalized):
            raise UserError("Use the `owner/repo` format.")
        repos = await self.settings.get_list(interaction.guild_id, "github_repos")
        if normalized in repos:
            raise UserError(f"`{normalized}` is already tracked.")
        repos.append(normalized)
        await self.settings.set(interaction.guild_id, "github_repos", ",".join(repos))
        await interaction.response.send_message(
            embed=embeds.success("Repository added", f"Now tracking `{normalized}`."),
            ephemeral=True,
        )

    @github.command(name="remove", description="Stop tracking a repository.")
    @app_commands.describe(repo="Repository in owner/repo format")
    @app_commands.default_permissions(manage_guild=True)
    async def remove(self, interaction: discord.Interaction, repo: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        normalized = repo.strip()
        repos = await self.settings.get_list(interaction.guild_id, "github_repos")
        if normalized not in repos:
            raise UserError(f"`{normalized}` is not tracked.")
        repos.remove(normalized)
        await self.settings.set(interaction.guild_id, "github_repos", ",".join(repos))
        await interaction.response.send_message(
            embed=embeds.success("Repository removed", f"Stopped tracking `{normalized}`."),
            ephemeral=True,
        )

    @github.command(name="list", description="List the tracked repositories.")
    async def list_repos(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        repos = await self.settings.get_list(interaction.guild_id, "github_repos")
        text = "\n".join(f"• `{repo}`" for repo in repos) or "No repository is tracked."
        await interaction.response.send_message(
            embed=embeds.info("Tracked repositories", text), ephemeral=True
        )

    @github.command(name="status", description="Show how the GitHub feed is running.")
    async def status(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        channel_id = await self.settings.get_int(interaction.guild_id, "github_channel_id")
        repos = await self.settings.get_list(interaction.guild_id, "github_repos")
        pending = await self.queue.count(PENDING)
        failed = await self.queue.count(FAILED)
        last_seen = await self.queue.last_received_at()

        if self._receiver_active:
            urls = "\n".join(f"• `{url}`" for url in self.webhook.urls)
            mode = f"webhook, listening on\n{urls}"
        else:
            mode = f"polling every {POLL_MINUTES} minutes"
        last = "never"
        if last_seen:
            with contextlib.suppress(ValueError):
                last = discord.utils.format_dt(datetime.fromisoformat(last_seen), "R")
        lines = [
            f"**Mode:** {mode}",
            f"**Channel:** {f'<#{channel_id}>' if channel_id else 'not set'}",
            f"**Repositories:** {len(repos)}",
            f"**Queue:** {pending} pending, {failed} failed",
            f"**Last delivery:** {last}",
        ]
        if not self._receiver_active:
            lines.append(
                "Set `GITHUB_WEBHOOK_SECRETS` to entries such as `s3cret:@:8080` "
                "to receive events instantly instead of polling."
            )
        await interaction.response.send_message(
            embed=embeds.info("GitHub feed", "\n".join(lines)), ephemeral=True
        )

    async def _resolve_channel(self, guild_id: int) -> discord.TextChannel | None:
        channel_id = await self.settings.get_int(guild_id, "github_channel_id")
        if channel_id is None:
            return None
        channel = self.bot.get_channel(channel_id)
        return channel if isinstance(channel, discord.TextChannel) else None

    def _ensure_session(self) -> aiohttp.ClientSession:
        if self.session is None:
            self.session = aiohttp.ClientSession(
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "Oddargen-Discord-Bot",
                }
            )
        return self.session

    @tasks.loop(seconds=FLUSH_SECONDS)
    async def flush(self) -> None:
        try:
            await self.publisher.flush()
            self._flushes += 1
            if self._flushes % PRUNE_EVERY == 0:
                await self.queue.prune()
        except Exception:
            logger.exception("GitHub publisher cycle failed")

    @flush.before_loop
    async def before_flush(self) -> None:
        await self.bot.wait_until_ready()

    @tasks.loop(minutes=POLL_MINUTES)
    async def poll(self) -> None:
        """Fallback source when no webhook receiver is configured."""
        logger.debug("GitHub poll cycle for %d guild(s)", len(self.bot.guilds))
        for guild in self.bot.guilds:
            channel_id = await self.settings.get_int(guild.id, "github_channel_id")
            if channel_id is None:
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, discord.TextChannel):
                continue
            for repo in await self.settings.get_list(guild.id, "github_repos"):
                await self._poll_repo(guild.id, channel, repo)

    @poll.before_loop
    async def before_poll(self) -> None:
        await self.bot.wait_until_ready()

    async def _poll_repo(self, guild_id: int, channel: discord.TextChannel, repo: str) -> None:
        logger.debug("GitHub poll guild=%s repo=%s channel=%s", guild_id, repo, channel.id)
        session = self._ensure_session()
        url = f"https://api.github.com/repos/{repo}/events?per_page=30"
        headers: dict[str, str] = {}
        token = self.bot.settings.github_token_value
        if token:
            headers["Authorization"] = f"Bearer {token}"
        etag = self._etags.get((guild_id, repo))
        if etag:
            headers["If-None-Match"] = etag
        try:
            async with session.get(url, headers=headers) as response:
                if response.status == 304:
                    logger.debug("GitHub repo=%s unchanged for guild %s", repo, guild_id)
                    return
                if response.status == 404:
                    logger.warning("GitHub repository not found: %s (guild %s)", repo, guild_id)
                    return
                if response.status in {403, 429}:
                    logger.warning(
                        "GitHub rate limit reached for %s (guild %s, reset %s)",
                        repo,
                        guild_id,
                        response.headers.get("X-RateLimit-Reset") or "unknown",
                    )
                    return
                if response.status >= 400:
                    logger.warning(
                        "GitHub API %s for %s (guild %s)", response.status, repo, guild_id
                    )
                    return
                new_etag = response.headers.get("ETag")
                if new_etag:
                    self._etags[(guild_id, repo)] = new_etag
                events = await response.json()
        except (aiohttp.ClientError, TimeoutError):
            logger.warning("GitHub request failed for %s (guild %s)", repo, guild_id, exc_info=True)
            return
        if not isinstance(events, list):
            logger.warning("GitHub returned a non-list payload for %s (guild %s)", repo, guild_id)
            return
        logger.debug("GitHub repo=%s returned %d event(s)", repo, len(events))

        first_poll = not await self.seen.has_any(guild_id, repo)
        if first_poll:
            logger.debug(
                "GitHub first poll for guild=%s repo=%s; priming seen state", guild_id, repo
            )
        for event in reversed(events):
            event_id = event.get("id")
            if not event_id:
                continue
            if await self.seen.seen(guild_id, repo, str(event_id)):
                continue
            await self.seen.mark(guild_id, repo, str(event_id), str(event.get("created_at") or ""))
            if first_poll:
                continue
            embed = format_event(repo, event)
            if embed is None:
                continue
            try:
                await channel.send(embed=embed)
                logger.info(
                    "Posted GitHub event guild=%s repo=%s event=%s channel=%s",
                    guild_id,
                    repo,
                    event_id,
                    channel.id,
                )
            except discord.HTTPException:
                logger.warning(
                    "Cannot post a GitHub event guild=%s repo=%s event=%s channel=%s",
                    guild_id,
                    repo,
                    event_id,
                    channel.id,
                    exc_info=True,
                )
        await self.seen.prune(guild_id, repo)
