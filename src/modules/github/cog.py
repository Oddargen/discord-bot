"""GitHub feed: poll repository events and post them to a channel."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord.ext import commands, tasks

from cog import ModuleCog
from guild_settings import GuildSettings
from modules.github.formatter import format_event
from modules.github.repository import GitHubSeenRepository

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)


class GitHubCog(ModuleCog):
    module_name = "github"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.seen = GitHubSeenRepository(bot.db)
        self.session: aiohttp.ClientSession | None = None

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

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

    async def cog_unload(self) -> None:
        self.poll.cancel()
        if self.session is not None:
            await self.session.close()
            self.session = None

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if not self.poll.is_running():
            self.poll.start()

    @tasks.loop(minutes=5)
    async def poll(self) -> None:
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
        session = self._ensure_session()
        url = f"https://api.github.com/repos/{repo}/events?per_page=30"
        headers: dict[str, str] = {}
        token = self.bot.settings.github_token_value
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with session.get(url, headers=headers) as response:
                if response.status == 404:
                    logger.warning("GitHub repository not found: %s", repo)
                    return
                if response.status == 403:
                    logger.warning("GitHub rate limit reached for %s", repo)
                    return
                if response.status >= 400:
                    logger.warning("GitHub API %s for %s", response.status, repo)
                    return
                events = await response.json()
        except (aiohttp.ClientError, TimeoutError):
            logger.warning("GitHub request failed for %s", repo, exc_info=True)
            return
        if not isinstance(events, list):
            return

        first_poll = not await self.seen.has_any(guild_id, repo)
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
            except discord.HTTPException:
                logger.warning(
                    "Cannot post a GitHub event to channel %s", channel.id, exc_info=True
                )
        await self.seen.prune(guild_id, repo)
