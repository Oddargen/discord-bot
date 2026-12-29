"""Turn GitHub repository events and webhook payloads into Discord embeds."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import discord

from ui import embeds

BODY_LIMIT = 400
FOOTER = "GitHub"


def _truncate(text: str, limit: int = BODY_LIMIT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _link(label: str, url: str | None) -> str:
    return f"[{label}]({url})" if url else label


def _finish(embed: discord.Embed, repo: str, actor: str, footer: str = FOOTER) -> discord.Embed:
    embed.add_field(name="Author", value=actor, inline=True)
    embed.add_field(name="Repository", value=f"`{repo}`", inline=True)
    embed.set_footer(text=footer)
    return embed


def _push_embed(ref: str, commits: list[dict[str, Any]]) -> discord.Embed | None:
    if not commits:
        return None
    branch = ref.rsplit("/", 1)[-1] or "?"
    lines: list[str] = []
    for commit in commits[:3]:
        sha = str(commit.get("sha") or commit.get("id") or "")[:7]
        message = str(commit.get("message") or "").splitlines()[0]
        url = commit.get("url") or commit.get("html_url")
        lines.append(f"[`{sha}`]({url}) {message}" if url else f"`{sha}` {message}")
    if len(commits) > 3:
        lines.append(f"… and {len(commits) - 3} more")
    return embeds.embed(
        title=f"Commits on `{branch}`",
        description="\n".join(lines),
        color=embeds.COLOR_INFO,
    )


def format_event(repo: str, event: dict[str, Any]) -> discord.Embed | None:
    """Format one entry of the ``/repos/{owner}/{repo}/events`` timeline."""
    kind = event.get("type")
    payload = event.get("payload") or {}
    actor = (event.get("actor") or {}).get("login") or "unknown"

    if kind == "IssuesEvent":
        issue = payload.get("issue") or {}
        action = str(payload.get("action") or "updated")
        if action not in {"opened", "closed", "reopened"}:
            return None
        titles = {
            "opened": "Issue opened",
            "closed": "Issue closed",
            "reopened": "Issue reopened",
        }
        title = titles[action]
        issue_title = issue.get("title") or (
            f"Issue #{issue.get('number')}" if issue.get("number") else "Issue"
        )
        url = issue.get("html_url") or (
            f"https://github.com/{repo}/issues/{issue.get('number')}" if issue.get("number") else ""
        )
        description = (
            f"[#{issue.get('number')} — {issue_title}]({url})"
            if url
            else f"#{issue.get('number')} — {issue_title}"
        )
        color = embeds.COLOR_SUCCESS if action == "closed" else embeds.COLOR_INFO
        result = embeds.embed(title=title, description=description, color=color)
    elif kind == "PullRequestEvent":
        pull = payload.get("pull_request") or {}
        action = str(payload.get("action") or "updated")
        if action not in {"opened", "closed", "reopened"}:
            return None
        if action == "closed" and pull.get("merged"):
            title = "Pull request merged"
            color = embeds.COLOR_SUCCESS
        else:
            titles = {
                "opened": "Pull request opened",
                "closed": "Pull request closed",
                "reopened": "Pull request reopened",
            }
            title = titles[action]
            color = embeds.COLOR_INFO
        pull_title = pull.get("title") or (
            f"Pull request #{pull.get('number')}" if pull.get("number") else "Pull request"
        )
        url = pull.get("html_url") or (
            f"https://github.com/{repo}/pull/{pull.get('number')}" if pull.get("number") else ""
        )
        description = (
            f"[#{pull.get('number')} — {pull_title}]({url})"
            if url
            else f"#{pull.get('number')} — {pull_title}"
        )
        result = embeds.embed(title=title, description=description, color=color)
    elif kind == "PushEvent":
        result = _push_embed(str(payload.get("ref") or ""), payload.get("commits") or [])
        if result is None:
            return None
    elif kind == "ReleaseEvent":
        if payload.get("action") != "published":
            return None
        release = payload.get("release") or {}
        name = release.get("name") or release.get("tag_name") or "release"
        title = "New release"
        result = embeds.embed(
            title=title,
            description=f"[{name}]({release.get('html_url')})",
            color=embeds.COLOR_SUCCESS,
        )
    else:
        return None

    result = _finish(result, repo, actor)
    created_at = event.get("created_at")
    if created_at:
        with contextlib.suppress(ValueError):
            result.timestamp = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    return result


def _format_release(payload: dict[str, Any]) -> discord.Embed | None:
    if payload.get("action") not in {"published", "released", "prereleased"}:
        return None
    release = payload.get("release") or {}
    name = release.get("name") or release.get("tag_name") or "release"
    title = "New pre-release" if release.get("prerelease") else "New release"
    description = _link(name, release.get("html_url"))
    body = _truncate(str(release.get("body") or ""))
    if body:
        description += f"\n\n{body}"
    result = embeds.embed(title=title, description=description, color=embeds.COLOR_SUCCESS)
    if release.get("tag_name"):
        result.add_field(name="Tag", value=f"`{release['tag_name']}`", inline=True)
    return result


def _format_issue(payload: dict[str, Any]) -> discord.Embed | None:
    action = str(payload.get("action") or "")
    titles = {
        "opened": "Issue opened",
        "closed": "Issue closed",
        "reopened": "Issue reopened",
    }
    if action not in titles:
        return None
    issue = payload.get("issue") or {}
    label = f"#{issue.get('number')} — {issue.get('title') or 'Issue'}"
    color = embeds.COLOR_SUCCESS if action == "closed" else embeds.COLOR_INFO
    return embeds.embed(
        title=titles[action],
        description=_link(label, issue.get("html_url")),
        color=color,
    )


def _format_issue_comment(payload: dict[str, Any]) -> discord.Embed | None:
    if payload.get("action") != "created":
        return None
    issue = payload.get("issue") or {}
    comment = payload.get("comment") or {}
    kind = "pull request" if issue.get("pull_request") else "issue"
    label = f"#{issue.get('number')} — {issue.get('title') or kind}"
    description = _link(label, comment.get("html_url") or issue.get("html_url"))
    body = _truncate(str(comment.get("body") or ""))
    if body:
        description += "\n\n" + "\n".join(f"> {line}" for line in body.splitlines()[:6])
    return embeds.embed(
        title=f"New comment on {kind}",
        description=description,
        color=embeds.COLOR_INFO,
    )


def _format_pull_request(payload: dict[str, Any]) -> discord.Embed | None:
    action = str(payload.get("action") or "")
    pull = payload.get("pull_request") or {}
    if action not in {"opened", "closed", "reopened"}:
        return None
    if action == "closed" and pull.get("merged"):
        title = "Pull request merged"
        color = embeds.COLOR_SUCCESS
    else:
        title = {
            "opened": "Pull request opened",
            "closed": "Pull request closed",
            "reopened": "Pull request reopened",
        }[action]
        color = embeds.COLOR_INFO
    label = f"#{pull.get('number')} — {pull.get('title') or 'Pull request'}"
    return embeds.embed(
        title=title,
        description=_link(label, pull.get("html_url")),
        color=color,
    )


def _format_review(payload: dict[str, Any]) -> discord.Embed | None:
    if payload.get("action") != "submitted":
        return None
    review = payload.get("review") or {}
    pull = payload.get("pull_request") or {}
    states = {
        "approved": ("Pull request approved", embeds.COLOR_SUCCESS),
        "changes_requested": ("Changes requested", embeds.COLOR_WARNING),
    }
    title, color = states.get(
        str(review.get("state") or ""), ("Pull request review", embeds.COLOR_INFO)
    )
    label = f"#{pull.get('number')} — {pull.get('title') or 'Pull request'}"
    description = _link(label, review.get("html_url") or pull.get("html_url"))
    body = _truncate(str(review.get("body") or ""))
    if body:
        description += f"\n\n{body}"
    return embeds.embed(title=title, description=description, color=color)


def _format_push(payload: dict[str, Any]) -> discord.Embed | None:
    ref = str(payload.get("ref") or "")
    if not ref.startswith("refs/heads/"):
        return None
    return _push_embed(ref, payload.get("commits") or [])


_WEBHOOK_FORMATTERS: dict[str, Callable[[dict[str, Any]], discord.Embed | None]] = {
    "release": _format_release,
    "issues": _format_issue,
    "issue_comment": _format_issue_comment,
    "pull_request": _format_pull_request,
    "pull_request_review": _format_review,
    "push": _format_push,
}


def format_webhook(repo: str, event: str, payload: dict[str, Any]) -> discord.Embed | None:
    """Format a GitHub webhook delivery, or ``None`` when the event is not posted."""
    formatter = _WEBHOOK_FORMATTERS.get(event)
    if formatter is None:
        return None
    embed = formatter(payload)
    if embed is None:
        return None
    actor = (payload.get("sender") or {}).get("login") or "unknown"
    result = _finish(embed, repo, actor, footer=f"{FOOTER} · {event}")
    result.timestamp = datetime.now(UTC)
    return result
