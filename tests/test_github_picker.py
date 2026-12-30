"""`/github webhook browse`: list an owner's repositories and register picks in bulk."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import discord
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from config import Settings
from database import Database
from errors import UserError
from guild_settings import GuildSettings
from modules.github.browse import GitHubRepoLister, RepoInfo
from modules.github.cog import GitHubCog
from modules.github.hooks import (
    GitHubHook,
    GitHubHookClient,
    GitHubHookError,
    now_iso,
)
from modules.github.migrations import MIGRATIONS
from modules.github.picker import MAX_SELECTION, PAGE_SIZE, RepoPicker
from modules.github.webhook import WEBHOOK_PATH

PUBLIC_URL = "https://bot.example.com"
ENDPOINT = f"{PUBLIC_URL}{WEBHOOK_PATH}"


def repo(name: str, *, private: bool = False, archived: bool = False) -> RepoInfo:
    return RepoInfo(full_name=name, private=private, archived=archived)


class FakeGitHub:
    """Repository listing plus the hook routes, over real HTTP."""

    def __init__(self) -> None:
        self.repos: list[dict[str, Any]] = []
        self.requests: list[tuple[str, str]] = []
        self.fail_hooks: dict[str, int] = {}
        self.next_id = 500

    def app(self) -> web.Application:
        application = web.Application()
        application.router.add_get("/orgs/{owner}/repos", self.list_org)
        application.router.add_get("/users/{owner}/repos", self.list_user)
        application.router.add_get("/repos/{owner}/{repo}", self.read_repo)
        application.router.add_post("/repos/{owner}/{repo}/hooks", self.create)
        application.router.add_patch("/repos/{owner}/{repo}/hooks/{hook_id}", self.update)
        application.router.add_delete("/repos/{owner}/{repo}/hooks/{hook_id}", self.delete)
        return application

    async def list_org(self, request: web.Request) -> web.Response:
        self.requests.append(("GET", request.path_qs))
        if request.match_info["owner"] not in {"acme", "octo"}:
            return web.json_response({"message": "nope"}, status=404)
        return self._page(request)

    async def list_user(self, request: web.Request) -> web.Response:
        self.requests.append(("GET", request.path_qs))
        if request.match_info["owner"] != "someone":
            return web.json_response({"message": "nope"}, status=404)
        return self._page(request)

    def _page(self, request: web.Request) -> web.Response:
        page = int(request.query.get("page", 1))
        start = (page - 1) * 100
        return web.json_response(self.repos[start : start + 100])

    async def read_repo(self, request: web.Request) -> web.Response:
        return web.json_response({"full_name": request.path.rsplit("/repos/", 1)[1]})

    async def create(self, request: web.Request) -> web.Response:
        name = request.path.removeprefix("/repos/").removesuffix("/hooks")
        self.requests.append(("POST", request.path))
        if name in self.fail_hooks:
            return web.json_response({"message": "nope"}, status=self.fail_hooks[name])
        await request.json()
        self.next_id += 1
        return web.json_response({"id": self.next_id}, status=201)

    async def update(self, request: web.Request) -> web.Response:
        self.requests.append(("PATCH", request.path))
        return web.json_response({"id": int(request.match_info["hook_id"])})

    async def delete(self, request: web.Request) -> web.Response:
        self.requests.append(("DELETE", request.path))
        return web.Response(status=204)

    def posts(self) -> list[str]:
        return [path for method, path in self.requests if method == "POST"]


class FakeResponse:
    def __init__(self) -> None:
        self.embed = None
        self.view = None
        self.deferred = False
        self.edits: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []

    def is_done(self) -> bool:
        return self.deferred

    async def defer(self, **kwargs: Any) -> None:
        self.deferred = True

    async def send_message(self, content: Any = None, **kwargs: Any) -> None:
        self.messages.append({"content": content, **kwargs})
        self.embed = kwargs.get("embed")

    async def edit_message(self, **kwargs: Any) -> None:
        self.edits.append(kwargs)
        self.embed = kwargs.get("embed")


class FakeFollowup:
    def __init__(self, response: FakeResponse) -> None:
        self.response = response

    async def send(self, **kwargs: Any) -> None:
        self.response.embed = kwargs.get("embed")
        self.response.view = kwargs.get("view")


class FakeInteraction:
    guild_id = 1
    channel_id = 42

    def __init__(self, user_id: int = 1) -> None:
        self.user = SimpleNamespace(id=user_id)
        self.response = FakeResponse()
        self.followup = FakeFollowup(self.response)
        self.data: dict[str, Any] = {}

    async def edit_original_response(self, **kwargs: Any) -> None:
        self.response.edits.append(kwargs)
        self.response.embed = kwargs.get("embed")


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

    def hook_client(token: str) -> GitHubHookClient:
        return GitHubHookClient(cog._ensure_session(), token, api_url=api_url)

    def lister(token: str) -> GitHubRepoLister:
        return GitHubRepoLister(cog._ensure_session(), token, api_url=api_url)

    cog._hook_client = hook_client  # type: ignore[method-assign]
    cog._repo_lister = lister  # type: ignore[method-assign]
    return cog


def picker(repos: list[RepoInfo], *, tracked: set[str] | None = None) -> RepoPicker:
    async def on_register(interaction: discord.Interaction, names: list[str]) -> Any:
        interaction.registered = names  # type: ignore[attr-defined]
        from ui import embeds

        return embeds.success("done")

    return RepoPicker(
        owner="acme",
        repos=repos,
        tracked=tracked or set(),
        invoker_id=1,
        on_register=on_register,
    )


def select_of(view: RepoPicker) -> discord.ui.Select:
    return next(child for child in view.children if isinstance(child, discord.ui.Select))


def button(view: RepoPicker, label: str) -> discord.ui.Button:
    return next(
        child
        for child in view.children
        if isinstance(child, discord.ui.Button) and child.label == label
    )


async def choose(view: RepoPicker, values: list[str], user_id: int = 1) -> FakeInteraction:
    interaction = FakeInteraction(user_id)
    interaction.data = {"values": values}
    await view.choose(interaction)  # type: ignore[arg-type]
    return interaction


# --- listing ---------------------------------------------------------------


async def test_lister_reads_organisation_repositories() -> None:
    fake = FakeGitHub()
    fake.repos = [
        {"full_name": "acme/one", "private": False, "archived": False},
        {"full_name": "acme/two", "private": True, "archived": False},
        {"full_name": "acme/old", "private": False, "archived": True},
        {"full_name": "acme/gone", "disabled": True},
        {"not_a_dict": True},
    ]
    async with TestServer(fake.app()) as server:
        lister = GitHubRepoLister(
            __import__("aiohttp").ClientSession(),
            "gh-token",
            api_url=str(server.make_url("")).rstrip("/"),
        )
        try:
            repos = await lister.list("acme")
        finally:
            await lister.session.close()

    assert [item.full_name for item in repos] == ["acme/one", "acme/two", "acme/old"]
    assert repos[1].private is True
    assert repos[2].archived is True
    assert fake.requests[0][1].startswith("/orgs/acme/repos?per_page=100&page=1")


async def test_lister_falls_back_to_the_user_endpoint() -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": "someone/thing"}]
    async with TestServer(fake.app()) as server:
        lister = GitHubRepoLister(
            __import__("aiohttp").ClientSession(),
            "gh-token",
            api_url=str(server.make_url("")).rstrip("/"),
        )
        try:
            repos = await lister.list("someone")
        finally:
            await lister.session.close()

    assert [item.full_name for item in repos] == ["someone/thing"]
    assert [path.split("?")[0] for _, path in fake.requests] == [
        "/orgs/someone/repos",
        "/users/someone/repos",
    ]


async def test_lister_paginates_and_stops_at_the_cap() -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": f"acme/r{index:03d}"} for index in range(150)]
    async with TestServer(fake.app()) as server:
        session = __import__("aiohttp").ClientSession()
        try:
            api_url = str(server.make_url("")).rstrip("/")
            every = await GitHubRepoLister(session, "gh-token", api_url=api_url).list("acme")
            capped = await GitHubRepoLister(session, "gh-token", api_url=api_url, limit=120).list(
                "acme"
            )
        finally:
            await session.close()

    assert len(every) == 150
    assert len(capped) == 120
    assert every[0].full_name == "acme/r000"


async def test_lister_reports_an_unknown_owner() -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        session = __import__("aiohttp").ClientSession()
        try:
            lister = GitHubRepoLister(
                session, "gh-token", api_url=str(server.make_url("")).rstrip("/")
            )
            with pytest.raises(GitHubHookError, match="not a user or organisation"):
                await lister.list("nobody")
        finally:
            await session.close()


# --- panel -----------------------------------------------------------------


def test_picker_marks_tracked_private_and_archived() -> None:
    view = picker(
        [repo("acme/one", private=True), repo("acme/two", archived=True)], tracked={"acme/one"}
    )
    options = select_of(view).options

    assert [option.default for option in options] == [False, False]
    assert options[0].description == "tracked · private"
    assert options[1].description == "archived"
    assert "1 already tracked" in (view.embed().description or "")


def test_picker_disables_register_and_edges() -> None:
    view = picker([repo(f"acme/r{index}") for index in range(PAGE_SIZE * 2)])
    assert button(view, "Register").disabled is True
    assert button(view, "◀").disabled is True
    assert button(view, "▶").disabled is False


async def test_picker_keeps_picks_across_pages() -> None:
    names = [f"acme/r{index:02d}" for index in range(PAGE_SIZE + 3)]
    view = picker([repo(name) for name in names])

    await choose(view, ["acme/r00", "acme/r01"])

    assert view.selected == {"acme/r00", "acme/r01"}
    assert [option.default for option in select_of(view).options][:3] == [True, True, False]
    assert button(view, "Register 2").disabled is False

    await view.next(FakeInteraction())  # type: ignore[arg-type]
    assert view.page == 1
    await choose(view, ["acme/r26"])

    assert view.selected == {"acme/r00", "acme/r01", "acme/r26"}

    await view.previous(FakeInteraction())  # type: ignore[arg-type]
    assert view.page == 0
    assert [option.default for option in select_of(view).options][:3] == [True, True, False]


async def test_picker_drops_a_pick_that_is_unselected() -> None:
    view = picker([repo("acme/one"), repo("acme/two")])
    await choose(view, ["acme/one", "acme/two"])
    await choose(view, ["acme/two"])
    assert view.selected == {"acme/two"}


async def test_picker_refuses_another_users_click() -> None:
    view = picker([repo("acme/one")])
    stranger = FakeInteraction(user_id=99)

    assert await view.interaction_check(stranger) is False  # type: ignore[arg-type]
    assert stranger.response.messages[0]["ephemeral"] is True
    assert "belongs to someone else" in stranger.response.messages[0]["content"]
    assert await view.interaction_check(FakeInteraction()) is True  # type: ignore[arg-type]


async def test_picker_refuses_more_than_the_cap() -> None:
    view = picker([repo(f"acme/r{index}") for index in range(PAGE_SIZE)])
    view.selected = {f"acme/full{index}" for index in range(MAX_SELECTION)}
    view.selected = set(list(view.selected)[:MAX_SELECTION])
    first = next(iter(view.selected))

    interaction = await choose(view, [f"acme/r{index}" for index in range(PAGE_SIZE)])

    assert len(view.selected) == MAX_SELECTION
    assert first in view.selected, "the selection is left as it was"
    assert "At most" in interaction.response.messages[0]["content"]


async def test_picker_submit_hands_the_sorted_names_over() -> None:
    view = picker([repo("acme/b"), repo("acme/a")])
    await choose(view, ["acme/b", "acme/a"])

    interaction = FakeInteraction()
    await view.submit(interaction)  # type: ignore[arg-type]

    assert interaction.registered == ["acme/a", "acme/b"]
    assert view.is_finished() is True
    assert interaction.response.edits[-1]["view"] is None
    assert interaction.response.embed.title == "done"


# --- command + bulk registration -------------------------------------------


async def test_browse_registers_every_pick(database: Database) -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": "acme/one"}, {"full_name": "acme/two"}]
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            interaction = FakeInteraction()
            await cog.browse_webhooks.callback(cog, interaction, "acme")
            view = interaction.response.view
            assert isinstance(view, RepoPicker)

            await choose(view, ["acme/one", "acme/two"])
            submit = FakeInteraction()
            await view.submit(submit)  # type: ignore[arg-type]
        finally:
            await cog.cog_unload()

    assert sorted(fake.posts()) == ["/repos/acme/one/hooks", "/repos/acme/two/hooks"]
    hooks = await cog.hooks.all()
    assert sorted(hook.repo for hook in hooks) == ["acme/one", "acme/two"]
    assert all(hook.url == ENDPOINT for hook in hooks)
    assert len({hook.repo for hook in hooks}) == 2
    assert len({hook.secret for hook in hooks}) == 2, "each repository gets its own secret"
    settings = GuildSettings(database)
    assert sorted(await settings.get_list(1, "github_repos")) == ["acme/one", "acme/two"]
    assert await settings.get_int(1, "github_channel_id") == 42
    description = submit.response.embed.description or ""
    assert "2 webhook(s) registered" in description
    assert "<#42>" in description


async def test_browse_guesses_the_owner_from_a_tracked_repository(database: Database) -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": "acme/one"}]
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            await cog.settings.set(1, "github_repos", "acme/old")
            await cog.browse_webhooks.callback(cog, FakeInteraction(), None)
        finally:
            await cog.cog_unload()

    assert fake.requests[0][1].startswith("/orgs/acme/repos")


async def test_browse_needs_a_public_url(database: Database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(GITHUB_WEBHOOK_PUBLIC_URL=""), server)
        with pytest.raises(UserError, match="GITHUB_WEBHOOK_PUBLIC_URL"):
            await cog.browse_webhooks.callback(cog, FakeInteraction(), "acme")
        await cog.cog_unload()


async def test_browse_names_the_owner_when_it_cannot_guess(database: Database) -> None:
    fake = FakeGitHub()
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        with pytest.raises(UserError, match="which user or organisation"):
            await cog.browse_webhooks.callback(cog, FakeInteraction())
        await cog.cog_unload()


async def test_bulk_register_skips_a_hook_that_already_points_here(database: Database) -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": "acme/one"}, {"full_name": "acme/two"}]
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            await cog.hooks.save(GitHubHook("acme/one", 11, "s3cret", ENDPOINT, now_iso()))
            interaction = FakeInteraction()
            await cog.browse_webhooks.callback(cog, interaction, "acme")
            view = interaction.response.view
            await choose(view, ["acme/one", "acme/two"])
            submit = FakeInteraction()
            await view.submit(submit)  # type: ignore[arg-type]
        finally:
            await cog.cog_unload()

    assert fake.posts() == ["/repos/acme/two/hooks"]
    assert "already registered" in (submit.response.embed.description or "")
    settings = GuildSettings(database)
    assert sorted(await settings.get_list(1, "github_repos")) == ["acme/one", "acme/two"]


async def test_bulk_register_reports_one_failure_and_keeps_the_rest(database: Database) -> None:
    fake = FakeGitHub()
    fake.repos = [{"full_name": "acme/one"}, {"full_name": "acme/two"}]
    fake.fail_hooks = {"acme/two": 403}
    async with TestServer(fake.app()) as server:
        cog = await build(database, make_settings(), server)
        try:
            interaction = FakeInteraction()
            await cog.browse_webhooks.callback(cog, interaction, "acme")
            view = interaction.response.view
            await choose(view, ["acme/one", "acme/two"])
            submit = FakeInteraction()
            await view.submit(submit)  # type: ignore[arg-type]
        finally:
            await cog.cog_unload()

    embed = submit.response.embed
    assert embed.title == "Some webhooks failed"
    assert "`acme/two`" in (embed.description or "")
    assert await cog.hooks.get("acme/one") is not None
    assert await cog.hooks.get("acme/two") is None
    assert await GuildSettings(database).get_list(1, "github_repos") == ["acme/one"]


def test_browse_command_is_registered() -> None:
    names = {command.qualified_name for command in GitHubCog.github.walk_commands()}
    assert {"github webhook browse", "github webhook register"} <= names
