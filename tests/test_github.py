"""GitHub event formatting and deduplication."""

from __future__ import annotations

from modules.github.formatter import format_event, format_webhook
from modules.github.migrations import MIGRATIONS
from modules.github.repository import GitHubSeenRepository


def test_issue_event() -> None:
    embed = format_event(
        "o/r",
        {
            "type": "IssuesEvent",
            "actor": {"login": "octo"},
            "payload": {
                "action": "opened",
                "issue": {"number": 3, "title": "Bug", "html_url": "https://x"},
            },
            "created_at": "2026-01-01T00:00:00Z",
        },
    )
    assert embed is not None
    assert embed.title == "Issue opened"
    assert "#3" in (embed.description or "")


def test_pull_request_merged() -> None:
    embed = format_event(
        "o/r",
        {
            "type": "PullRequestEvent",
            "actor": {"login": "octo"},
            "payload": {
                "action": "closed",
                "pull_request": {
                    "number": 4,
                    "title": "Feature",
                    "html_url": "https://x",
                    "merged": True,
                },
            },
        },
    )
    assert embed is not None
    assert embed.title == "Pull request merged"


def test_push_event() -> None:
    embed = format_event(
        "o/r",
        {
            "type": "PushEvent",
            "actor": {"login": "octo"},
            "payload": {
                "ref": "refs/heads/main",
                "commits": [{"sha": "abcdef123456", "message": "Fix\nDetails", "url": "https://x"}],
            },
        },
    )
    assert embed is not None
    assert "main" in embed.title
    assert "`abcdef1`" in (embed.description or "")
    assert "`abcdef1`" in (embed.description or "")


def test_release_event() -> None:
    embed = format_event(
        "o/r",
        {
            "type": "ReleaseEvent",
            "actor": {"login": "octo"},
            "payload": {
                "action": "published",
                "release": {"name": "v1.0", "tag_name": "v1.0", "html_url": "https://x"},
            },
        },
    )
    assert embed is not None
    assert embed.title == "New release"
    assert "v1.0" in (embed.description or "")


def test_unknown_event_is_ignored() -> None:
    assert format_event("o/r", {"type": "WatchEvent"}) is None


def test_noisy_actions_are_ignored() -> None:
    assert (
        format_event(
            "o/r",
            {
                "type": "IssuesEvent",
                "payload": {"action": "labeled", "issue": {"number": 1}},
            },
        )
        is None
    )
    assert format_event("o/r", {"type": "PushEvent", "payload": {"commits": []}}) is None
    assert (
        format_event(
            "o/r",
            {"type": "ReleaseEvent", "payload": {"action": "edited", "release": {}}},
        )
        is None
    )


async def test_seen_repository(database) -> None:
    await database.migrate("github", MIGRATIONS)
    repo = GitHubSeenRepository(database)
    assert not await repo.has_any(1, "o/r")
    await repo.mark(1, "o/r", "e1", "2026-01-01T00:00:00+00:00")
    assert await repo.has_any(1, "o/r")
    assert await repo.seen(1, "o/r", "e1")
    assert not await repo.seen(1, "o/r", "e2")
    assert not await repo.seen(2, "o/r", "e1")


def test_webhook_release() -> None:
    embed = format_webhook(
        "o/r",
        "release",
        {
            "action": "published",
            "sender": {"login": "octo"},
            "release": {
                "name": "v1.2.0",
                "tag_name": "v1.2.0",
                "html_url": "https://x/releases/v1.2.0",
                "body": "Faster sync",
            },
        },
    )
    assert embed is not None
    assert embed.title == "New release"
    assert "v1.2.0" in (embed.description or "")
    assert "Faster sync" in (embed.description or "")
    assert "release" in (embed.footer.text or "")


def test_webhook_prerelease() -> None:
    embed = format_webhook(
        "o/r",
        "release",
        {"action": "prereleased", "release": {"tag_name": "v2.0.0-rc1", "prerelease": True}},
    )
    assert embed is not None
    assert embed.title == "New pre-release"


def test_webhook_issue_comment() -> None:
    embed = format_webhook(
        "o/r",
        "issue_comment",
        {
            "action": "created",
            "sender": {"login": "octo"},
            "issue": {"number": 12, "title": "Crash on start", "html_url": "https://x/issues/12"},
            "comment": {"body": "Same here on 3.12", "html_url": "https://x/issues/12#c1"},
        },
    )
    assert embed is not None
    assert embed.title == "New comment on issue"
    assert "#12" in (embed.description or "")
    assert "Same here" in (embed.description or "")


def test_webhook_issue_comment_on_pull_request() -> None:
    embed = format_webhook(
        "o/r",
        "issue_comment",
        {
            "action": "created",
            "issue": {"number": 5, "title": "Add cache", "pull_request": {"url": "https://x"}},
            "comment": {"body": "Nit: rename this", "html_url": "https://x/pull/5#c1"},
        },
    )
    assert embed is not None
    assert embed.title == "New comment on pull request"


def test_webhook_issue_opened() -> None:
    embed = format_webhook(
        "o/r",
        "issues",
        {
            "action": "opened",
            "sender": {"login": "octo"},
            "issue": {"number": 3, "title": "Bug", "html_url": "https://x/issues/3"},
        },
    )
    assert embed is not None
    assert embed.title == "Issue opened"
    assert "#3 — Bug" in (embed.description or "")


def test_webhook_pull_request_merged() -> None:
    embed = format_webhook(
        "o/r",
        "pull_request",
        {
            "action": "closed",
            "pull_request": {
                "number": 4,
                "title": "Feature",
                "merged": True,
                "html_url": "https://x",
            },
        },
    )
    assert embed is not None
    assert embed.title == "Pull request merged"


def test_webhook_review_states() -> None:
    approved = format_webhook(
        "o/r",
        "pull_request_review",
        {
            "action": "submitted",
            "review": {"state": "approved", "html_url": "https://x"},
            "pull_request": {"number": 4, "title": "Feature"},
        },
    )
    assert approved is not None
    assert approved.title == "Pull request approved"

    requested = format_webhook(
        "o/r",
        "pull_request_review",
        {
            "action": "submitted",
            "review": {"state": "changes_requested", "body": "Tests are missing"},
            "pull_request": {"number": 4, "title": "Feature"},
        },
    )
    assert requested is not None
    assert requested.title == "Changes requested"
    assert "Tests are missing" in (requested.description or "")


def test_webhook_push() -> None:
    embed = format_webhook(
        "o/r",
        "push",
        {
            "ref": "refs/heads/main",
            "commits": [{"id": "abcdef123456", "message": "Fix\nDetails", "url": "https://x"}],
        },
    )
    assert embed is not None
    assert "main" in embed.title
    assert "`abcdef1`" in (embed.description or "")


def test_webhook_ignores_noise() -> None:
    assert format_webhook("o/r", "watch", {"action": "started"}) is None
    assert format_webhook("o/r", "push", {"ref": "refs/tags/v1", "commits": [{"id": "a"}]}) is None
    assert format_webhook("o/r", "push", {"ref": "refs/heads/main", "commits": []}) is None
    assert format_webhook("o/r", "issues", {"action": "labeled", "issue": {"number": 1}}) is None
    assert format_webhook("o/r", "issue_comment", {"action": "deleted", "issue": {}}) is None
    assert format_webhook("o/r", "release", {"action": "edited", "release": {}}) is None


def test_github_commands_are_unchanged() -> None:
    from modules.github.cog import GitHubCog

    assert {command.name for command in GitHubCog.github.commands} >= {
        "channel",
        "add",
        "remove",
        "list",
        "status",
    }


def test_webhook_commands_are_nested_under_github() -> None:
    from modules.github.cog import GitHubCog

    names = {command.qualified_name for command in GitHubCog.github.walk_commands()}
    assert {"github webhook register", "github webhook list", "github webhook remove"} <= names
