"""Signed GitHub webhook endpoint and per-guild fan-out."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from aiohttp.test_utils import TestClient, TestServer

from guild_settings import GuildSettings
from modules.github.hooks import GitHubHook, GitHubHookRepository
from modules.github.migrations import MIGRATIONS
from modules.github.queue import PENDING, GitHubDeliveryRepository
from modules.github.service import GitHubWebhookService
from modules.github.webhook import (
    HEALTH_PATH,
    WEBHOOK_PATH,
    WebhookReceiver,
    create_app,
    verify_any,
)

SECRET = "s3cret"


def static(*secrets: str):
    """A secrets provider that always returns the same values."""

    async def provider() -> list[str]:
        return list(secrets)

    return provider


def sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def release_payload(repo: str = "o/r") -> dict[str, Any]:
    return {
        "action": "published",
        "sender": {"login": "octo"},
        "repository": {"full_name": repo},
        "release": {"tag_name": "v1.0.0", "name": "v1.0.0", "html_url": "https://x/v1"},
    }


def test_signature_round_trip() -> None:
    from modules.github.webhook import verify_signature

    body = b'{"a":1}'
    assert verify_signature(SECRET, body, sign(body))
    assert not verify_signature(SECRET, body, sign(body, "other"))
    assert not verify_signature(SECRET, body, None)
    assert not verify_signature(SECRET, body, "sha1=deadbeef")
    assert not verify_signature(SECRET, b'{"a":2}', sign(body))


def test_any_registered_secret_is_accepted() -> None:
    body = b'{"a":1}'
    secrets = ["first", "second"]
    assert verify_any(secrets, body, sign(body, "second"))
    assert verify_any(secrets, body, sign(body, "first"))
    assert not verify_any(secrets, body, sign(body, "third"))
    assert not verify_any([], body, sign(body, "first"))
    assert not verify_any(secrets, body, None)


def test_receiver_needs_a_port() -> None:
    async def handler(event: str, delivery: str, payload: dict) -> int:
        return 0

    assert not WebhookReceiver(static(SECRET), handler, port=0).enabled
    assert WebhookReceiver(static(SECRET), handler, port=8080).enabled
    assert WebhookReceiver(static(SECRET), handler, port=8080).url.endswith(WEBHOOK_PATH)


def test_receiver_prefers_the_public_url() -> None:
    async def handler(event: str, delivery: str, payload: dict) -> int:
        return 0

    receiver = WebhookReceiver(
        static(SECRET),
        handler,
        host="127.0.0.1",
        port=8080,
        public_url="https://bot.example.com/",
    )
    assert receiver.url == f"https://bot.example.com{WEBHOOK_PATH}"


async def test_endpoint_rejects_bad_signature() -> None:
    called: list[str] = []

    async def handler(event: str, delivery: str, payload: dict) -> int:
        called.append(event)
        return 1

    async with TestClient(TestServer(create_app(static(SECRET), handler))) as client:
        body = json.dumps(release_payload()).encode()
        response = await client.post(
            WEBHOOK_PATH,
            data=body,
            headers={
                "X-GitHub-Event": "release",
                "X-GitHub-Delivery": "d1",
                "X-Hub-Signature-256": sign(body, "wrong"),
            },
        )
        assert response.status == 401
    assert called == []


async def test_endpoint_requires_github_headers() -> None:
    async def handler(event: str, delivery: str, payload: dict) -> int:
        return 1

    async with TestClient(TestServer(create_app(static(SECRET), handler))) as client:
        body = json.dumps(release_payload()).encode()
        response = await client.post(
            WEBHOOK_PATH, data=body, headers={"X-Hub-Signature-256": sign(body)}
        )
        assert response.status == 400


async def test_endpoint_answers_ping_without_queueing() -> None:
    called: list[str] = []

    async def handler(event: str, delivery: str, payload: dict) -> int:
        called.append(event)
        return 1

    async with TestClient(TestServer(create_app(static(SECRET), handler))) as client:
        body = json.dumps({"zen": "Non-blocking is better than blocking."}).encode()
        response = await client.post(
            WEBHOOK_PATH,
            data=body,
            headers={
                "X-GitHub-Event": "ping",
                "X-GitHub-Delivery": "d1",
                "X-Hub-Signature-256": sign(body),
            },
        )
        assert response.status == 200
        assert await response.json() == {"queued": 0}
        health = await client.get(HEALTH_PATH)
        assert health.status == 200
    assert called == []


async def test_endpoint_queues_signed_delivery(database, settings) -> None:
    await database.migrate("github", MIGRATIONS)
    settings_repo = GuildSettings(database)
    await settings_repo.ensure_schema()
    await settings_repo.set(7, "github_repos", "o/r")
    await settings_repo.set(8, "github_repos", "someone/else")
    queue = GitHubDeliveryRepository(database)
    hooks = GitHubHookRepository(database)
    await hooks.save(GitHubHook("o/r", 1, SECRET, "https://bot.example.com/github/webhook", "now"))
    service = GitHubWebhookService(queue, hooks, settings)
    assert await service.secrets() == [SECRET]

    async with TestClient(TestServer(create_app(service.secrets, service.handle))) as client:
        body = json.dumps(release_payload()).encode()
        response = await client.post(
            WEBHOOK_PATH,
            data=body,
            headers={
                "X-GitHub-Event": "release",
                "X-GitHub-Delivery": "d1",
                "X-Hub-Signature-256": sign(body),
            },
        )
        assert response.status == 202
        assert await response.json() == {"queued": 1}

        repeat = await client.post(
            WEBHOOK_PATH,
            data=body,
            headers={
                "X-GitHub-Event": "release",
                "X-GitHub-Delivery": "d1",
                "X-Hub-Signature-256": sign(body),
            },
        )
        assert await repeat.json() == {"queued": 0}

    assert await queue.count(PENDING) == 1
    pending = await queue.pending()
    assert pending[0].guild_id == 7
    assert pending[0].repo == "o/r"


async def test_service_ignores_uninteresting_events(database, settings) -> None:
    await database.migrate("github", MIGRATIONS)
    settings_repo = GuildSettings(database)
    await settings_repo.ensure_schema()
    await settings_repo.set(7, "github_repos", "o/r")
    queue = GitHubDeliveryRepository(database)
    hooks = GitHubHookRepository(database)
    service = GitHubWebhookService(queue, hooks, settings)

    assert await service.handle("watch", "d1", release_payload()) == 0
    assert await service.handle("release", "d2", {"action": "published"}) == 0
    assert await queue.count(PENDING) == 0
