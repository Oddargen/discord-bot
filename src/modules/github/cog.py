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
from modules.github.browse import GitHubRepoLister
from modules.github.formatter import format_event
from modules.github.hooks import (
    EVENTS,
    GitHubHook,
    GitHubHookClient,
    GitHubHookError,
    GitHubHookRepository,
    new_secret,
    now_iso,
)
from modules.github.picker import RepoPicker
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
        self.hooks = GitHubHookRepository(bot.db)
        self.webhook = GitHubWebhookService(self.queue, self.hooks, bot.settings)
        self.publisher = GitHubPublisher(self.queue, self._resolve_channel)
        self.session: aiohttp.ClientSession | None = None
        self._etags: dict[tuple[int, str], str] = {}
        self._receiver_active = False
        self._flushes = 0

    async def cog_load(self) -> None:
        await self.settings.ensure_schema()
        if self.webhook.enabled:
            self._receiver_active = await self.webhook.start()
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

    webhook = app_commands.Group(
        name="webhook",
        description="Manage the webhooks the bot creates on GitHub.",
        parent=github,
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

        hooks = await self.hooks.all()
        if self._receiver_active:
            mode = f"webhook on `{self.webhook.url}`"
        else:
            mode = f"polling every {POLL_MINUTES} minutes"
        last = "never"
        if last_seen:
            with contextlib.suppress(ValueError):
                last = discord.utils.format_dt(datetime.fromisoformat(last_seen), "R")
        lines = [
            f"**Mode:** {mode}",
            f"**Webhooks:** {len(hooks)} registered",
            f"**Channel:** {f'<#{channel_id}>' if channel_id else 'not set'}",
            f"**Repositories:** {len(repos)}",
            f"**Queue:** {pending} pending, {failed} failed",
            f"**Last delivery:** {last}",
        ]
        if not self._receiver_active:
            lines.append(
                "Set `GITHUB_WEBHOOK_PORT` and `GITHUB_WEBHOOK_PUBLIC_URL`, then run "
                "`/github webhook register` to receive events instantly instead of polling."
            )
        await interaction.response.send_message(
            embed=embeds.info("GitHub feed", "\n".join(lines)), ephemeral=True
        )

    @webhook.command(
        name="register", description="Create or refresh the GitHub webhook of a repository."
    )
    @app_commands.describe(repo="Repository in owner/repo format")
    @app_commands.default_permissions(manage_guild=True)
    async def register_webhook(self, interaction: discord.Interaction, repo: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        normalized = repo.strip()
        if not REPO_PATTERN.fullmatch(normalized):
            raise UserError("Use the `owner/repo` format.")
        if not self.bot.settings.github_webhook_public_url:
            raise UserError(
                "Set `GITHUB_WEBHOOK_PUBLIC_URL` to the address GitHub can reach, then restart."
            )
        token = self.bot.settings.github_token_value
        if not token:
            raise UserError(
                "Set `GITHUB_TOKEN` to a token that can manage webhooks — `admin:repo_hook` "
                "on a classic token, `Webhooks: Read and write` on a fine-grained one — "
                "then restart."
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        hook = await self._register(normalized, token)

        repos = await self.settings.get_list(interaction.guild_id, "github_repos")
        added = hook.repo not in {item.lower() for item in repos}
        if added:
            repos.append(hook.repo)
            await self.settings.set(interaction.guild_id, "github_repos", ",".join(repos))

        lines = [
            f"GitHub sends `{', '.join(EVENTS)}` for `{hook.repo}` to `{hook.url}`.",
        ]
        if added:
            lines.append(f"`{hook.repo}` was added to this server's tracked repositories.")
        if not self._receiver_active:
            lines.append(
                "The receiver is off: set `GITHUB_WEBHOOK_PORT` so the bot listens on that address."
            )
        if not await self.settings.get_int(interaction.guild_id, "github_channel_id"):
            lines.append("No channel yet: set one with `/github channel`.")
        await interaction.followup.send(
            embed=embeds.success("Webhook registered", "\n".join(lines)), ephemeral=True
        )

    @webhook.command(
        name="browse",
        description="Pick repositories from a list and register their webhooks at once.",
    )
    @app_commands.describe(owner="GitHub user or organisation to list")
    @app_commands.default_permissions(manage_guild=True)
    async def browse_webhooks(
        self, interaction: discord.Interaction, owner: str | None = None
    ) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        if not self.bot.settings.github_webhook_public_url:
            raise UserError(
                "Set `GITHUB_WEBHOOK_PUBLIC_URL` to the address GitHub can reach, then restart."
            )
        token = self.bot.settings.github_token_value
        if not token:
            raise UserError(
                "Set `GITHUB_TOKEN` to a token that can manage webhooks — `admin:repo_hook` "
                "on a classic token, `Webhooks: Read and write` on a fine-grained one — "
                "then restart."
            )
        tracked = await self.settings.get_list(interaction.guild_id, "github_repos")
        owner = (owner or self._guess_owner(tracked) or "").strip()
        if not owner:
            raise UserError(
                "Say which user or organisation to list: `/github webhook browse Oddargen`."
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            repos = await self._repo_lister(token).list(owner)
        except GitHubHookError as exc:
            raise UserError(str(exc)) from exc
        if not repos:
            raise UserError(f"`{owner}` has no repository this token can see.")

        view = RepoPicker(
            owner=owner,
            repos=repos,
            tracked=set(tracked),
            invoker_id=interaction.user.id,
            on_register=self._register_many,
            receiver_ready=self._receiver_active,
        )
        message = await interaction.followup.send(embed=view.embed(), view=view, ephemeral=True)
        view.message = message if isinstance(message, discord.Message) else None

    @webhook.command(name="list", description="List the webhooks the bot created on GitHub.")
    async def list_webhooks(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        hooks = await self.hooks.all()
        if not hooks:
            description = "No webhook registered yet. Run `/github webhook register`."
        else:
            current = self.webhook.url
            lines = []
            for hook in hooks[:15]:
                stale = "" if hook.url == current else " — stale URL, register it again"
                lines.append(f"• `{hook.repo}` (hook {hook.hook_id}){stale}")
            if len(hooks) > 15:
                lines.append(f"… and {len(hooks) - 15} more")
            description = "\n".join(lines)
        await interaction.response.send_message(
            embed=embeds.info("Registered webhooks", description), ephemeral=True
        )

    @webhook.command(name="remove", description="Delete the GitHub webhook of a repository.")
    @app_commands.describe(repo="Repository in owner/repo format")
    @app_commands.default_permissions(manage_guild=True)
    async def remove_webhook(self, interaction: discord.Interaction, repo: str) -> None:
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        hook = await self.hooks.get(repo.strip())
        if hook is None:
            raise UserError(f"No webhook is registered for `{repo.strip()}`.")
        token = self.bot.settings.github_token_value
        if token:
            await interaction.response.defer(ephemeral=True, thinking=True)
            client = self._hook_client(token)
            try:
                await client.delete(hook.repo, hook.hook_id)
            except GitHubHookError as exc:
                raise UserError(str(exc)) from exc
        await self.hooks.delete(hook.repo)
        logger.info("Removed GitHub webhook %s (hook %s)", hook.repo, hook.hook_id)
        description = f"`{hook.repo}` no longer sends events here."
        if not token:
            description += "\nDelete the hook in the repository settings on GitHub to stop it."
        await self._finish(interaction, embeds.success("Webhook removed", description))

    def _guess_owner(self, tracked: list[str]) -> str | None:
        return tracked[0].split("/")[0] if tracked else None

    async def _register_many(
        self, interaction: discord.Interaction, repos: list[str]
    ) -> discord.Embed:
        """Register every picked repository, then track it in this server."""
        token = self.bot.settings.github_token_value
        if not token:
            raise UserError("Set `GITHUB_TOKEN` so the bot can create webhooks, then restart.")
        if interaction.guild_id is None:
            raise UserError("This command can only be used in a server.")
        current = self.webhook.url
        registered: list[str] = []
        skipped: list[str] = []
        failed: list[str] = []
        for repo in repos:
            existing = await self.hooks.get(repo)
            if existing is not None and existing.url == current:
                skipped.append(repo)
                continue
            try:
                hook = await self._register(repo, token)
            except UserError as exc:
                failed.append(f"`{repo}` — {exc}")
                continue
            registered.append(hook.repo)

        tracked = await self.settings.get_list(interaction.guild_id, "github_repos")
        lowered = {item.lower() for item in tracked}
        added = [repo for repo in registered + skipped if repo.lower() not in lowered]
        if added:
            await self.settings.set(
                interaction.guild_id, "github_repos", ",".join([*tracked, *added])
            )

        lines = [f"{len(registered)} webhook(s) registered on `{current}`."]
        if skipped:
            lines.append(f"{len(skipped)} already registered, left untouched.")
        if added:
            lines.append(f"Now tracking {', '.join(f'`{repo}`' for repo in added[:10])}.")
        channel_id = await self.settings.get_int(interaction.guild_id, "github_channel_id")
        if channel_id is None and interaction.channel_id is not None:
            await self.settings.set(
                interaction.guild_id, "github_channel_id", str(interaction.channel_id)
            )
            lines.append(f"No channel was set: posting to <#{interaction.channel_id}>.")
        if failed:
            lines.append("**Failed:**\n" + "\n".join(failed[:10]))
        if not self._receiver_active:
            lines.append("The receiver is off: events will not arrive until it is on.")
        build = embeds.warning if failed else embeds.success
        title = "Some webhooks failed" if failed else "Webhooks registered"
        return build(title, "\n".join(lines))

    async def _register(self, repo: str, token: str) -> GitHubHook:
        url = self.webhook.url
        secret = new_secret()
        client = self._hook_client(token)
        existing = await self.hooks.get(repo)
        hook_id = 0
        if existing is not None:
            try:
                await client.update(repo, existing.hook_id, url, secret)
                hook_id = existing.hook_id
            except GitHubHookError as exc:
                if exc.status != 404:
                    raise UserError(str(exc)) from exc
        if not hook_id:
            try:
                hook_id = await client.create(repo, url, secret)
            except GitHubHookError as exc:
                raise UserError(str(exc)) from exc
        hook = GitHubHook(repo.lower(), hook_id, secret, url, now_iso())
        await self.hooks.save(hook)
        logger.info("Registered GitHub webhook %s (hook %s) on %s", hook.repo, hook_id, url)
        return hook

    def _hook_client(self, token: str) -> GitHubHookClient:
        return GitHubHookClient(self._ensure_session(), token)

    def _repo_lister(self, token: str) -> GitHubRepoLister:
        return GitHubRepoLister(self._ensure_session(), token)

    async def _finish(self, interaction: discord.Interaction, embed: discord.Embed) -> None:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)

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
