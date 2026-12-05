"""Read-only GitHub repository, issue and pull request lookup."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=15)
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Oddargen/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _repo(value: str) -> str | None:
    value = value.strip()
    return value if REPO_RE.fullmatch(value) else None


async def github_lookup(
    action: str,
    repo: str = "",
    number: int | None = None,
    query: str = "",
    *,
    token: str | None = None,
    session_factory: Any = aiohttp.ClientSession,
) -> str:
    action = action.strip().lower()
    repo = _repo(repo) or ""
    headers = _headers(token)
    try:
        async with session_factory(timeout=TIMEOUT) as session:
            if action == "repo":
                if not repo:
                    return json.dumps({"error": "repo must be owner/name"})
                async with session.get(
                    f"https://api.github.com/repos/{repo}", headers=headers
                ) as response:
                    response.raise_for_status()
                    data = await response.json()
                return json.dumps(
                    {
                        "repo": data.get("full_name"),
                        "description": data.get("description"),
                        "url": data.get("html_url"),
                        "stars": data.get("stargazers_count"),
                        "forks": data.get("forks_count"),
                        "language": data.get("language"),
                        "default_branch": data.get("default_branch"),
                        "open_issues": data.get("open_issues_count"),
                    },
                    ensure_ascii=False,
                )
            if action in {"issue", "pr"}:
                if not repo or not number:
                    return json.dumps({"error": "repo and number are required"})
                endpoint = "issues" if action == "issue" else "pulls"
                async with session.get(
                    f"https://api.github.com/repos/{repo}/{endpoint}/{int(number)}",
                    headers=headers,
                ) as response:
                    response.raise_for_status()
                    data = await response.json()
                return json.dumps(
                    {
                        "type": action,
                        "title": data.get("title"),
                        "state": data.get("state"),
                        "merged": data.get("merged"),
                        "user": (data.get("user") or {}).get("login"),
                        "url": data.get("html_url"),
                        "created_at": data.get("created_at"),
                        "body": str(data.get("body") or "")[:2000],
                    },
                    ensure_ascii=False,
                )
            if action == "search":
                query = query.strip()
                if not query:
                    return json.dumps({"error": "query is required"})
                async with session.get(
                    "https://api.github.com/search/repositories",
                    params={"q": query, "per_page": 5},
                    headers=headers,
                ) as response:
                    response.raise_for_status()
                    data = await response.json()
                return json.dumps(
                    {
                        "query": query,
                        "results": [
                            {
                                "repo": item.get("full_name"),
                                "description": item.get("description"),
                                "url": item.get("html_url"),
                                "stars": item.get("stargazers_count"),
                            }
                            for item in (data.get("items") or [])[:5]
                        ],
                    },
                    ensure_ascii=False,
                )
            if action == "file":
                if not repo or not query.strip():
                    return json.dumps({"error": "repo and path are required"})
                path = quote(query.strip(), safe="/")
                async with session.get(
                    f"https://api.github.com/repos/{repo}/contents/{path}", headers=headers
                ) as response:
                    response.raise_for_status()
                    data = await response.json()
                if isinstance(data, list):
                    entries = [item.get("name") for item in data]
                    return json.dumps(
                        {"repo": repo, "path": query, "entries": entries},
                        ensure_ascii=False,
                    )
                return json.dumps(
                    {
                        "repo": repo,
                        "path": query,
                        "size": data.get("size"),
                        "download_url": data.get("download_url"),
                    },
                    ensure_ascii=False,
                )
    except Exception as exc:
        return json.dumps({"error": f"github lookup failed: {exc}"})
    return json.dumps({"error": f"Unknown action: {action}"})
