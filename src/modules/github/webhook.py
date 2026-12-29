"""Inbound GitHub webhook endpoint.

GitHub delivers every subscribed event as one signed HTTP request. The handler
answers as soon as the delivery is queued, because a delivery that takes more
than ten seconds is recorded as failed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from aiohttp import web

from modules.github.endpoints import WebhookEndpoint

logger = logging.getLogger(__name__)

WEBHOOK_PATH = "/github/webhook"
HEALTH_PATH = "/github/healthz"
SIGNATURE_HEADER = "X-Hub-Signature-256"
EVENT_HEADER = "X-GitHub-Event"
DELIVERY_HEADER = "X-GitHub-Delivery"
MAX_BODY = 8 * 1024 * 1024

DeliveryHandler = Callable[[str, str, dict[str, Any]], Awaitable[int]]


def verify_signature(secret: str, body: bytes, signature: str | None) -> bool:
    """Compare ``X-Hub-Signature-256`` with the HMAC of the raw body."""
    if not signature or not signature.startswith("sha256="):
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature.removeprefix("sha256="))


def create_app(secret: str, handler: DeliveryHandler) -> web.Application:
    app = web.Application(client_max_size=MAX_BODY)

    async def webhook(request: web.Request) -> web.Response:
        body = await request.read()
        if not verify_signature(secret, body, request.headers.get(SIGNATURE_HEADER)):
            logger.warning("Rejected GitHub delivery remote=%s", request.remote)
            return web.json_response({"error": "invalid signature"}, status=401)

        event = request.headers.get(EVENT_HEADER, "")
        delivery_id = request.headers.get(DELIVERY_HEADER, "")
        if not event or not delivery_id:
            return web.json_response({"error": "missing GitHub headers"}, status=400)
        try:
            payload = json.loads(body)
        except ValueError:
            return web.json_response({"error": "invalid JSON"}, status=400)
        if not isinstance(payload, dict):
            return web.json_response({"error": "invalid payload"}, status=400)

        if event == "ping":
            logger.info("GitHub webhook ping: %s", payload.get("zen") or "pong")
            return web.json_response({"queued": 0})

        queued = await handler(event, delivery_id, payload)
        logger.debug("GitHub delivery event=%s id=%s queued=%d", event, delivery_id, queued)
        return web.json_response({"queued": queued}, status=202)

    async def health(request: web.Request) -> web.Response:
        return web.Response(text="ok")

    app.router.add_post(WEBHOOK_PATH, webhook)
    app.router.add_get(HEALTH_PATH, health)
    return app


class WebhookReceiver:
    """Own the aiohttp server that receives GitHub deliveries."""

    def __init__(
        self,
        secret: str | None,
        handler: DeliveryHandler,
        *,
        host: str = "0.0.0.0",
        port: int = 0,
    ) -> None:
        self.secret = secret or ""
        self.handler = handler
        self.host = host
        self.port = port
        self._runner: web.AppRunner | None = None

    @property
    def enabled(self) -> bool:
        """A receiver without a secret would accept forged deliveries."""
        return bool(self.secret) and self.port > 0

    @property
    def url(self) -> str:
        host = "127.0.0.1" if self.host in {"0.0.0.0", "::", ""} else self.host
        return f"http://{host}:{self.port}{WEBHOOK_PATH}"

    async def start(self) -> bool:
        if not self.enabled:
            return False
        runner = web.AppRunner(create_app(self.secret, self.handler), access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        try:
            await site.start()
        except OSError:
            logger.error(
                "GitHub webhook receiver cannot bind %s:%d", self.host, self.port, exc_info=True
            )
            await runner.cleanup()
            return False
        self._runner = runner
        logger.info("GitHub webhook receiver on %s", self.url)
        return True

    async def stop(self) -> None:
        if self._runner is None:
            return
        await self._runner.cleanup()
        self._runner = None
        logger.info("GitHub webhook receiver stopped")


class WebhookListeners:
    """Every configured endpoint, started and stopped together.

    Each port keeps its own secret, so a webhook configured for one repository
    can be revoked without touching the others.
    """

    def __init__(
        self,
        endpoints: Sequence[WebhookEndpoint],
        handler: DeliveryHandler,
        *,
        host: str = "0.0.0.0",
    ) -> None:
        self.endpoints = list(endpoints)
        self.host = host
        self._receivers = [
            WebhookReceiver(endpoint.secret, handler, host=host, port=endpoint.port)
            for endpoint in self.endpoints
        ]

    @property
    def enabled(self) -> bool:
        return any(receiver.enabled for receiver in self._receivers)

    @property
    def urls(self) -> list[str]:
        return [receiver.url for receiver in self._receivers]

    async def start(self) -> int:
        """Bind every endpoint; returns how many are listening."""
        listening = 0
        for receiver in self._receivers:
            if await receiver.start():
                listening += 1
        return listening

    async def stop(self) -> None:
        for receiver in self._receivers:
            await receiver.stop()
