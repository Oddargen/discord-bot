"""GitHub feed: poll repository events and post them to a channel."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from cog import ModuleCog
from errors import UserError
from guild_settings import GuildSettings
from modules.github.formatter import format_event
from modules.github.repository import GitHubSeenRepository
from ui import embeds

if TYPE_CHECKING:
    from bot import DiscordBot

logger = logging.getLogger(__name__)

REPO_PATTERN = re.compile(r"^[\w.-]+/[\w.-]+$")


class GitHubCog(ModuleCog):
    module_name = "github"

    def __init__(self, bot: DiscordBot) -> None:
        super().__init__(bot)
        self.settings = GuildSettings(bot.db)
        self.seen = GitHubSeenRepository(bot.db)
        self.session: aiohttp.ClientSession | None = None

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()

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
        try:
            async with session.get(url, headers=headers) as response:
                if response.status == 404:
                    logger.warning("GitHub repository not found: %s (guild %s)", repo, guild_id)
                    return
                if response.status == 403:
                    logger.warning("GitHub rate limit reached for %s (guild %s)", repo, guild_id)
                    return
                if response.status >= 400:
                    logger.warning(
                        "GitHub API %s for %s (guild %s)", response.status, repo, guild_id
                    )
                    return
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
