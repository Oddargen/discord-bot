"""List the repositories of a user or organisation, to choose from in Discord."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp

from modules.github.hooks import DEFAULT_API_URL, GitHubHookError

PER_PAGE = 100
MAX_REPOS = 200


@dataclass(frozen=True, slots=True)
class RepoInfo:
    """One repository offered in the picker."""

    full_name: str
    private: bool
    archived: bool


class GitHubRepoLister:
    """Read a user's or organisation's repositories, newest activity first."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        *,
        api_url: str = DEFAULT_API_URL,
        limit: int = MAX_REPOS,
    ) -> None:
        self.session = session
        self.token = token
        self.api_url = api_url
        self.limit = limit

    async def list(self, owner: str) -> list[RepoInfo]:
        for path in (f"/orgs/{owner}/repos", f"/users/{owner}/repos"):
            repos = await self._collect(path)
            if repos is not None:
                return repos
        raise GitHubHookError(
            f"`{owner}` is not a user or organisation this token can see, or the token "
            "needs the `repo` scope (classic) / `Metadata: Read-only` plus selected "
            "repositories (fine-grained)"
        )

    async def _collect(self, path: str) -> list[RepoInfo] | None:
        """Return the repositories, or ``None`` when the owner does not exist there."""
        found: list[RepoInfo] = []
        page = 1
        while len(found) < self.limit:
            status, payload = await self._get(
                f"{path}?per_page={PER_PAGE}&page={page}&type=all&sort=pushed"
            )
            if status == 404:
                return found or None
            if status != 200 or not isinstance(payload, list):
                raise GitHubHookError(_describe(status, payload))
            found.extend(_parse(payload))
            if len(payload) < PER_PAGE:
                break
            page += 1
        return found[: self.limit]

    async def _get(self, path: str) -> tuple[int, Any]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            async with self.session.get(
                f"{self.api_url}{path}",
                headers=headers,
                timeout=aiohttp.ClientTimeout(20),
            ) as response:
                try:
                    payload = await response.json()
                except (ValueError, aiohttp.ContentTypeError):
                    payload = []
                return response.status, payload
        except (TimeoutError, aiohttp.ClientError) as exc:
            raise GitHubHookError(f"GitHub is unreachable ({exc.__class__.__name__})") from exc


def _parse(payload: list[Any]) -> list[RepoInfo]:
    repos: list[RepoInfo] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = str(item.get("full_name") or "").strip()
        if not name or item.get("disabled"):
            continue
        repos.append(
            RepoInfo(
                full_name=name,
                private=bool(item.get("private")),
                archived=bool(item.get("archived")),
            )
        )
    return repos


def _describe(status: int, payload: Any) -> str:
    message = ""
    if isinstance(payload, dict):
        message = str(payload.get("message") or "").strip()
    hint = {
        401: "the token is invalid or expired",
        403: "the token cannot list these repositories",
        429: "GitHub is rate limiting this token, try again in a few minutes",
    }.get(status)
    summary = f"Cannot list the repositories (HTTP {status})"
    if hint:
        summary = f"{summary}: {hint}"
    return f"{summary}\n{message}" if message else summary
