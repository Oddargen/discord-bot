"""Turn GitHub repository events into Discord embeds."""

from __future__ import annotations

import contextlib
from datetime import datetime
from typing import Any

import discord

from ui import embeds


def format_event(repo: str, event: dict[str, Any]) -> discord.Embed | None:
    kind = event.get("type")
    payload = event.get("payload") or {}
    actor = (event.get("actor") or {}).get("login") or "inconnu"

    if kind == "IssuesEvent":
        issue = payload.get("issue") or {}
        action = str(payload.get("action") or "updated")
        if action not in {"opened", "closed", "reopened"}:
            return None
        titles = {
            "opened": "Issue ouverte",
            "closed": "Issue fermée",
            "reopened": "Issue rouverte",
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
            title = "Pull request fusionnée"
            color = embeds.COLOR_SUCCESS
        else:
            titles = {
                "opened": "Pull request ouverte",
                "closed": "Pull request fermée",
                "reopened": "Pull request rouverte",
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
        ref = str(payload.get("ref") or "")
        branch = ref.rsplit("/", 1)[-1] or "?"
        commits = payload.get("commits") or []
        if not commits:
            return None
        lines: list[str] = []
        for commit in commits[:3]:
            sha = str(commit.get("sha") or "")[:7]
            message = str(commit.get("message") or "").splitlines()[0]
            url = commit.get("url")
            lines.append(f"[`{sha}`]({url}) {message}" if url else f"`{sha}` {message}")
        result = embeds.embed(
            title=f"Commits sur `{branch}`",
            description="\n".join(lines) or "Aucun détail de commit.",
            color=embeds.COLOR_INFO,
        )
    elif kind == "ReleaseEvent":
        if payload.get("action") != "published":
            return None
        release = payload.get("release") or {}
        name = release.get("name") or release.get("tag_name") or "release"
        title = "Nouvelle release"
        result = embeds.embed(
            title=title,
            description=f"[{name}]({release.get('html_url')})",
            color=embeds.COLOR_SUCCESS,
        )
    else:
        return None

    result.add_field(name="Auteur", value=actor, inline=True)
    result.add_field(name="Dépôt", value=f"`{repo}`", inline=True)
    created_at = event.get("created_at")
    if created_at:
        with contextlib.suppress(ValueError):
            result.timestamp = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    result.set_footer(text="GitHub")
    return result
