"""Register GitHub webhooks through the API and keep their signing secrets.

GitHub only accepts a webhook whose ``config.secret`` matches what the receiver
verifies, so the bot generates a secret per repository, stores it and hands it
to GitHub in the same call. Nothing has to be copied by hand.
"""

from __future__ import annotations

import logging
import secrets as token_source
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import aiohttp

from database import Database

logger = logging.getLogger(__name__)

EVENTS = (
    "release",
    "issues",
    "issue_comment",
    "pull_request",
    "pull_request_review",
    "push",
)
DEFAULT_API_URL = "https://api.github.com"
SECRET_BYTES = 32

HINTS = {
    401: "the token is invalid or expired",
    404: "the repository does not exist or the token cannot see it",
    422: "GitHub refused the webhook configuration",
}
FINE_GRAINED_HINT = (
    "a fine-grained token needs the 'Webhooks: Read and write' repository permission "
    "and the repository selected, a classic token needs the admin:repo_hook scope"
)


@dataclass(frozen=True, slots=True)
class GitHubHook:
    """A webhook this bot created on GitHub."""

    repo: str
    hook_id: int
    secret: str
    url: str
    created_at: str


class GitHubHookError(Exception):
    """GitHub refused the call; the message is safe to show to a user."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GitHubHookRepository:
    """Remember the hook id and signing secret of every registered webhook."""

    def __init__(self, database: Database) -> None:
        self.db = database

    async def all(self) -> list[GitHubHook]:
        rows = await self.db.fetchall(
            """
            SELECT repo, hook_id, secret, url, created_at
            FROM github_webhooks
            ORDER BY repo
            """
        )
        return [
            GitHubHook(
                repo=str(row["repo"]),
                hook_id=int(row["hook_id"]),
                secret=str(row["secret"]),
                url=str(row["url"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    async def get(self, repo: str) -> GitHubHook | None:
        row = await self.db.fetchone(
            """
            SELECT repo, hook_id, secret, url, created_at
            FROM github_webhooks
            WHERE repo = ?
            """,
            (repo.lower(),),
        )
        if row is None:
            return None
        return GitHubHook(
            repo=str(row["repo"]),
            hook_id=int(row["hook_id"]),
            secret=str(row["secret"]),
            url=str(row["url"]),
            created_at=str(row["created_at"]),
        )

    async def secrets(self) -> list[str]:
        return [hook.secret for hook in await self.all()]

    async def save(self, hook: GitHubHook) -> None:
        await self.db.execute(
            """
            INSERT INTO github_webhooks (repo, hook_id, secret, url, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (repo) DO UPDATE SET
                hook_id = excluded.hook_id,
                secret = excluded.secret,
                url = excluded.url,
                created_at = excluded.created_at
            """,
            (hook.repo, hook.hook_id, hook.secret, hook.url, hook.created_at),
        )

    async def delete(self, repo: str) -> None:
        await self.db.execute("DELETE FROM github_webhooks WHERE repo = ?", (repo.lower(),))


def new_secret() -> str:
    return token_source.token_urlsafe(SECRET_BYTES)


class GitHubHookClient:
    """The three ``/repos/{owner}/{repo}/hooks`` calls the bot needs."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        *,
        api_url: str = DEFAULT_API_URL,
    ) -> None:
        self.session = session
        self.token = token
        self.api_url = api_url.rstrip("/")

    def _url(self, repo: str, hook_id: int | None = None) -> str:
        url = f"{self.api_url}/repos/{repo}/hooks"
        return f"{url}/{hook_id}" if hook_id is not None else url

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _config(self, url: str, secret: str) -> dict[str, str]:
        return {
            "url": url,
            "content_type": "json",
            "secret": secret,
            # https only, unless the bot is served over plain http.
            "insecure_ssl": "0" if url.lower().startswith("https://") else "1",
        }

    async def create(self, repo: str, url: str, secret: str) -> int:
        body = {
            "name": "web",
            "active": True,
            "events": list(EVENTS),
            "config": self._config(url, secret),
        }
        status, payload = await self._request("POST", self._url(repo), json=body)
        hook_id = payload.get("id")
        if status not in (200, 201) or not isinstance(hook_id, int):
            raise await self._failure(repo, status, payload, "create")
        return hook_id

    async def update(self, repo: str, hook_id: int, url: str, secret: str) -> None:
        body = {"active": True, "events": list(EVENTS), "config": self._config(url, secret)}
        status, payload = await self._request("PATCH", self._url(repo, hook_id), json=body)
        if status not in (200, 201):
            raise await self._failure(repo, status, payload, "update")

    async def delete(self, repo: str, hook_id: int) -> None:
        status, payload = await self._request("DELETE", self._url(repo, hook_id))
        if status not in (204, 404):
            raise await self._failure(repo, status, payload, "delete")

    async def _failure(
        self, repo: str, status: int, payload: dict[str, Any], action: str
    ) -> GitHubHookError:
        hint = HINTS.get(status)
        if status in (403, 404):
            hint = await self._permission_hint(repo)
        return GitHubHookError(_describe(status, payload, action, hint), status)

    async def _permission_hint(self, repo: str) -> str:
        """Say what is missing, using what the token can actually reach.

        A token that cannot even read the repository lacks access, not a
        permission: on a fine-grained token that means an unselected repository
        or a request still waiting for the organisation's approval.
        """
        if await self._can_read(repo) is False:
            return (
                "the token cannot read this repository — add it to the fine-grained "
                "token's selected repositories and make sure the organisation approved "
                "the token, or give a classic token the repo scope"
            )
        scopes = await self._token_scopes()
        if scopes:
            return f"the token scopes are {scopes}; a classic token needs admin:repo_hook"
        return FINE_GRAINED_HINT

    async def _can_read(self, repo: str) -> bool | None:
        try:
            async with self.session.get(
                f"{self.api_url}/repos/{repo}",
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(10),
            ) as response:
                if response.status == 200:
                    return True
                if response.status in (401, 403, 404):
                    return False
                return None
        except (TimeoutError, aiohttp.ClientError):
            return None

    async def _token_scopes(self) -> str | None:
        """Classic token scopes, or ``None`` when the token does not report any.

        GitHub only fills ``X-OAuth-Scopes`` for classic tokens, so an empty
        answer means either a fine-grained token or a classic one with no scope.
        """
        try:
            async with self.session.get(
                f"{self.api_url}/user",
                headers=self._headers(),
                timeout=aiohttp.ClientTimeout(10),
            ) as response:
                return (response.headers.get("X-OAuth-Scopes") or "").strip() or None
        except (TimeoutError, aiohttp.ClientError):
            return None

    async def _request(
        self, method: str, url: str, *, json: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        try:
            async with self.session.request(
                method, url, json=json, headers=self._headers(), timeout=aiohttp.ClientTimeout(15)
            ) as response:
                if response.status == 204:
                    return 204, {}
                try:
                    payload = await response.json()
                except (ValueError, aiohttp.ContentTypeError):
                    payload = {}
                return response.status, payload if isinstance(payload, dict) else {}
        except (TimeoutError, aiohttp.ClientError) as exc:
            raise GitHubHookError(f"GitHub is unreachable ({exc.__class__.__name__})") from exc


def _describe(status: int, payload: dict[str, Any], action: str, hint: str | None = None) -> str:
    hint = hint or HINTS.get(status)
    summary = f"Cannot {action} the webhook (HTTP {status})"
    if hint:
        summary = f"{summary}: {hint}"
    parts = [summary]
    message = str(payload.get("message") or "").strip()
    if message:
        parts.append(message)
    errors = payload.get("errors")
    if isinstance(errors, list) and errors and isinstance(errors[0], dict):
        detail = str(errors[0].get("message") or "").strip()
        if detail:
            parts.append(detail)
    return " — ".join(parts)


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
