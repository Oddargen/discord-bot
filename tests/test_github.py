"""GitHub event formatting and deduplication."""

from __future__ import annotations

from modules.github.formatter import format_event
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
    assert embed.title == "Issue ouverte"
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
    assert embed.title == "Pull request fusionnée"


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
    assert embed.title == "Nouvelle release"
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
