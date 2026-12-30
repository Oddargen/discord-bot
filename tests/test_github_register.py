"""`/github webhook register|list|remove` against a local fake GitHub API."""

from __future__ import annotations

import json
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from config import Settings
from database import Database
from errors import UserError
from guild_settings import GuildSettings
from modules.github.cog import GitHubCog
from modules.github.hooks import GitHubHook, GitHubHookClient, GitHubHookRepository
from modules.github.migrations import MIGRATIONS
from modules.github.webhook import WEBHOOK_PATH

PUBLIC_URL = "https://bot.example.com"


class FakeGitHub:
    """The three /hooks routes, recording what the client sends."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, str, dict[str, Any]]] = []
        self.hooks: dict[int, dict[str, Any]] = {}
        self.status = {"POST": 201, "PATCH": 200, "DELETE": 204}
        self.scopes: str | None = None
        self.repo_status = 200
        self.next_id = 77

    def app(self) -> web.Application:
        application = web.Application()
        application.router.add_get("/user", self.user)
        application.router.add_get("/repos/{owner}/{repo}", self.read_repo)
        application.router.add_post("/repos/{owner}/{repo}/hooks", self.create)
        application.router.add_patch("/repos/{owner}/{repo}/hooks/{hook_id}", self.update)
        application.router.add_delete("/repos/{owner}/{repo}/hooks/{hook_id}", self.delete)
        return application

    async def read_repo(self, request: web.Request) -> web.Response:
        if self.repo_status != 200:
            return web.json_response({"message": "nope"}, status=self.repo_status)
        return web.json_response(
            {"full_name": f"{request.match_info['owner']}/{request.match_info['repo']}"}
        )

    async def user(self, request: web.Request) -> web.Response:
        headers = {} if self.scopes is None else {"X-OAuth-Scopes": self.scopes}
        return web.json_response({"login": "octo"}, headers=headers)

    async def create(self, request: web.Request) -> web.Response:
        body = await request.json()
        self.requests.append(("POST", request.path, body))
        if self.status["POST"] >= 400:
            return web.json_response({"message": "nope"}, status=self.status["POST"])
        hook_id = self.next_id
        self.hooks[hook_id] = body
        return web.json_response({"id": hook_id}, status=201)

    async def update(self, request: web.Request) -> web.Response:
        body = await request.json()
        self.requests.append(("PATCH", request.path, body))
        hook_id = int(request.match_info["hook_id"])
        if self.status["PATCH"] >= 400:
            return web.json_response({"message": "nope"}, status=self.status["PATCH"])
        self.hooks[hook_id] = body
        return web.json_response({"id": hook_id})

    async def delete(self, request: web.Request) -> web.Response:
        self.requests.append(("DELETE", request.path, {}))
        if self.status["DELETE"] >= 400:
            return web.json_response({"message": "nope"}, status=self.status["DELETE"])
        self.hooks.pop(int(request.match_info["hook_id"]), None)
        return web.Response(status=204)


class FakeResponse:
    def __init__(self) -> None:
        self.embed = None
        self.deferred = False

    def is_done(self) -> bool:
        return self.deferred

    async def defer(self, **kwargs: Any) -> None:
        self.deferred = True

    async def send_message(self, **kwargs: Any) -> None:
        self.embed = kwargs.get("embed")


class FakeFollowup:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response

    async def send(self, **kwargs: Any) -> None:
        self.response.embed = kwargs.get("embed")


class FakeInteraction:
    guild_id = 1

    def __init__(self) -> None:
        self.response = FakeResponse()
        self.followup = FakeFollowup(self.response)


class FakeBot:
    guilds: tuple = ()

    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings

    def get_channel(self, channel_id: int) -> None:
        return None

    async def wait_until_ready(self) -> None:
        return None


def make_settings(**env: str) -> Settings:
    values = {
        "DISCORD_TOKEN": "token",
        "SYNC_COMMANDS": "false",
        "MONITOR_ENABLED": "false",
        "GITHUB_WEBHOOK_PUBLIC_URL": PUBLIC_URL,
        "GITHUB_WEBHOOK_PORT": "8080",
        "GITHUB_TOKEN": "gh-token",
    }
    values.update(env)
    return Settings(_env_file=None, **values)


async def build(database: Database, settings: Settings, server: TestServer) -> GitHubCog:
    await database.migrate("github", MIGRATIONS)
    await GuildSettings(database).ensure_schema()
    cog = GitHubCog(FakeBot(database, settings))  # type: ignore[arg-type]
    api_url = str(server.make_url("")).rstrip("/")

    def client_factory(token: str) -> GitHubHookClient:
        return GitHubHookClient(cog._ensure_session(), token, api_url=api_url)

    cog._hook_client = client_factory  # type: ignore[method-assign]
    return cog


async def test_register_creates_the_hook_and_tracks_the_repo(database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        interaction = FakeInteraction()
        try:
            await cog.register_webhook.callback(cog, interaction, "Oddargen/Discord-Bot")
        finally:
            await cog.cog_unload()

    method, path, body = fake.requests[0]
    assert (method, path) == ("POST", "/repos/Oddargen/Discord-Bot/hooks")
    assert body["config"]["url"] == f"{PUBLIC_URL}{WEBHOOK_PATH}"
    assert body["config"]["content_type"] == "json"
    assert body["config"]["insecure_ssl"] == "0"
    assert body["active"] is True
    assert "release" in body["events"] and "issue_comment" in body["events"]

    hook = await cog.hooks.get("oddargen/discord-bot")
    assert hook is not None and hook.hook_id == 77
    assert hook.secret == body["config"]["secret"]
    assert len(hook.secret) >= 32

    repos = await GuildSettings(database).get_list(1, "github_repos")
    assert repos == ["oddargen/discord-bot"]
    assert interaction.response.embed is not None
    assert "oddargen/discord-bot" in (interaction.response.embed.description or "")


async def test_registering_twice_updates_the_same_hook(database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
            first = await cog.hooks.get("o/r")
            await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
            second = await cog.hooks.get("o/r")
        finally:
            await cog.cog_unload()

    assert [method for method, _, _ in fake.requests] == ["POST", "PATCH"]
    assert fake.requests[1][1] == "/repos/o/r/hooks/77"
    assert first is not None and second is not None
    assert first.hook_id == second.hook_id == 77
    assert first.secret != second.secret, "a refresh rotates the secret"


async def test_register_recreates_a_hook_deleted_on_github(database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        await cog.hooks.save(GitHubHook("o/r", 5, "old", f"{PUBLIC_URL}{WEBHOOK_PATH}", "now"))
        fake.status["PATCH"] = 404
        try:
            await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
        finally:
            await cog.cog_unload()

    assert [method for method, _, _ in fake.requests] == ["PATCH", "POST"]
    hook = await cog.hooks.get("o/r")
    assert hook is not None and hook.hook_id == 77


async def test_register_reports_missing_configuration(database, settings) -> None:
    cog = GitHubCog(FakeBot(database, settings))  # type: ignore[arg-type]

    with pytest.raises(UserError, match="GITHUB_WEBHOOK_PUBLIC_URL"):
        await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")

    cog.bot.settings = make_settings(GITHUB_TOKEN="")
    with pytest.raises(UserError, match="GITHUB_TOKEN"):
        await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")

    cog.bot.settings = make_settings()
    with pytest.raises(UserError, match="owner/repo"):
        await cog.register_webhook.callback(cog, FakeInteraction(), "not-a-repo")


async def test_register_shows_github_errors(database) -> None:
    fake = FakeGitHub()
    fake.status["POST"] = 403
    fake.scopes = "repo, read:user"
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            with pytest.raises(UserError) as excinfo:
                await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
        finally:
            await cog.cog_unload()

    message = str(excinfo.value)
    assert "repo, read:user" in message
    assert "admin:repo_hook" in message
    assert await cog.hooks.get("o/r") is None


async def test_forbidden_hint_names_the_fine_grained_permission(database) -> None:
    fake = FakeGitHub()
    fake.status["POST"] = 403
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            with pytest.raises(UserError) as excinfo:
                await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
        finally:
            await cog.cog_unload()

    message = str(excinfo.value)
    assert "Webhooks: Read and write" in message
    assert "selected repositories" not in message
    assert await cog.hooks.get("o/r") is None


async def test_missing_repository_hint_mentions_the_selected_list(database) -> None:
    fake = FakeGitHub()
    fake.status["POST"] = 404
    fake.repo_status = 404
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            with pytest.raises(UserError, match="selected repositories"):
                await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
        finally:
            await cog.cog_unload()


async def test_unreadable_repository_points_at_the_token_approval(database) -> None:
    """A fine-grained token still waiting for the organisation's approval."""
    fake = FakeGitHub()
    fake.status["POST"] = 403
    fake.repo_status = 404
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            with pytest.raises(UserError) as excinfo:
                await cog.register_webhook.callback(cog, FakeInteraction(), "o/r")
        finally:
            await cog.cog_unload()

    message = str(excinfo.value)
    assert "cannot read this repository" in message
    assert "approved" in message


async def test_remove_deletes_the_hook_on_github(database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        await cog.hooks.save(GitHubHook("o/r", 77, "secret", f"{PUBLIC_URL}{WEBHOOK_PATH}", "now"))
        interaction = FakeInteraction()
        try:
            await cog.remove_webhook.callback(cog, interaction, "O/R")
        finally:
            await cog.cog_unload()

    assert fake.requests == [("DELETE", "/repos/o/r/hooks/77", {})]
    assert await cog.hooks.get("o/r") is None
    assert interaction.response.embed is not None


async def test_remove_forgets_a_hook_without_a_token(database) -> None:
    settings = make_settings(GITHUB_TOKEN="")
    await database.migrate("github", MIGRATIONS)
    cog = GitHubCog(FakeBot(database, settings))  # type: ignore[arg-type]
    await cog.hooks.save(GitHubHook("o/r", 77, "secret", f"{PUBLIC_URL}{WEBHOOK_PATH}", "now"))
    interaction = FakeInteraction()

    await cog.remove_webhook.callback(cog, interaction, "o/r")

    assert await cog.hooks.get("o/r") is None
    assert "GitHub" in (interaction.response.embed.description or "")


async def test_list_shows_a_stale_url(database) -> None:
    await database.migrate("github", MIGRATIONS)
    cog = GitHubCog(FakeBot(database, make_settings()))  # type: ignore[arg-type]
    interaction = FakeInteraction()

    await cog.list_webhooks.callback(cog, interaction)
    assert "No webhook registered" in (interaction.response.embed.description or "")

    await cog.hooks.save(GitHubHook("o/r", 77, "secret", "https://old.example.com/x", "now"))
    await cog.list_webhooks.callback(cog, interaction)
    description = interaction.response.embed.description or ""
    assert "`o/r` (hook 77)" in description
    assert "stale" in description


async def test_secrets_feed_the_receiver(database) -> None:
    await database.migrate("github", MIGRATIONS)
    cog = GitHubCog(FakeBot(database, make_settings(GITHUB_WEBHOOK_SECRET="static")))  # type: ignore[arg-type]
    await cog.hooks.save(GitHubHook("a/b", 1, "first", f"{PUBLIC_URL}{WEBHOOK_PATH}", "now"))
    await cog.hooks.save(GitHubHook("c/d", 2, "second", f"{PUBLIC_URL}{WEBHOOK_PATH}", "now"))

    assert await cog.webhook.secrets() == ["first", "second", "static"]


async def test_hook_repository_round_trip(database) -> None:
    await database.migrate("github", MIGRATIONS)
    repository = GitHubHookRepository(database)
    assert await repository.all() == []
    assert await repository.secrets() == []

    await repository.save(GitHubHook("o/r", 1, "one", "u", "t"))
    await repository.save(GitHubHook("x/y", 2, "two", "u", "t"))
    await repository.save(GitHubHook("o/r", 3, "three", "u", "t"))

    hooks = await repository.all()
    assert [(hook.repo, hook.hook_id, hook.secret) for hook in hooks] == [
        ("o/r", 3, "three"),
        ("x/y", 2, "two"),
    ]
    assert sorted(await repository.secrets()) == ["three", "two"]

    await repository.delete("O/R")
    assert [hook.repo for hook in await repository.all()] == ["x/y"]


async def test_client_sends_an_https_only_configuration(database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        api_url = str(server.make_url("")).rstrip("/")
        async with aiohttp.ClientSession() as session:
            client = GitHubHookClient(session, "token", api_url=api_url)
            hook_id = await client.create("o/r", "http://127.0.0.1:8080/github/webhook", "s")
            assert hook_id == 77
            await client.update("o/r", hook_id, "https://bot.example.com/github/webhook", "s2")
            await client.delete("o/r", hook_id)

    post = fake.requests[0][2]
    assert post["config"]["insecure_ssl"] == "1"
    patch = fake.requests[1][2]
    assert patch["config"]["insecure_ssl"] == "0"
    assert patch["config"]["secret"] == "s2"


async def test_client_reports_an_unreachable_api() -> None:
    async with aiohttp.ClientSession() as session:
        client = GitHubHookClient(session, "token", api_url="http://127.0.0.1:1")
        with pytest.raises(Exception) as excinfo:
            await client.create("o/r", "https://bot.example.com/github/webhook", "s")
    assert "unreachable" in str(excinfo.value)


async def test_client_sends_the_token(database) -> None:
    fake = FakeGitHub()
    seen: list[str] = []

    @web.middleware
    async def capture(request: web.Request, handler):
        seen.append(request.headers.get("Authorization", ""))
        return await handler(request)

    app = fake.app()
    app.middlewares.append(capture)
    async with TestServer(app) as server:
        api_url = str(server.make_url("")).rstrip("/")
        async with aiohttp.ClientSession() as session:
            await GitHubHookClient(session, "t0ken", api_url=api_url).create(
                "o/r", "https://bot.example.com/github/webhook", "s"
            )
    assert seen == ["Bearer t0ken"]


def test_events_cover_what_the_formatter_understands() -> None:
    from modules.github.formatter import format_webhook
    from modules.github.hooks import EVENTS

    payload = {
        "action": "published",
        "sender": {"login": "octo"},
        "repository": {"full_name": "o/r"},
        "release": {"tag_name": "v1", "name": "v1", "html_url": "https://x"},
    }
    assert format_webhook("o/r", "release", payload) is not None
    assert set(EVENTS) >= {"release", "issues", "issue_comment", "pull_request"}
    assert json.dumps(list(EVENTS))
