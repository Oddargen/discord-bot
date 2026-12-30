"""Route a GitHub delivery to every guild that tracks the repository."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from modules.github.formatter import format_webhook
from modules.github.webhook import WebhookReceiver

if TYPE_CHECKING:
    from config import Settings
    from modules.github.hooks import GitHubHookRepository
    from modules.github.queue import GitHubDeliveryRepository

logger = logging.getLogger(__name__)


class GitHubWebhookService:
    """Receive GitHub deliveries and queue one copy per interested guild."""

    def __init__(
        self,
        queue: GitHubDeliveryRepository,
        hooks: GitHubHookRepository,
        settings: Settings,
    ) -> None:
        self.queue = queue
        self.hooks = hooks
        self.static_secret = settings.github_webhook_secret_value
        self.receiver = WebhookReceiver(
            self.secrets,
            self.handle,
            host=settings.github_webhook_host,
            port=settings.github_webhook_port,
            public_url=settings.github_webhook_public_url,
        )

    @property
    def enabled(self) -> bool:
        return self.receiver.enabled

    @property
    def url(self) -> str:
        return self.receiver.url

    async def secrets(self) -> list[str]:
        """Secrets of the registered webhooks, plus the optional static one."""
        secrets = await self.hooks.secrets()
        if self.static_secret:
            secrets.append(self.static_secret)
        return secrets

    async def start(self) -> bool:
        return await self.receiver.start()

    async def stop(self) -> None:
        await self.receiver.stop()

    async def handle(self, event: str, delivery_id: str, payload: dict[str, Any]) -> int:
        """Queue a delivery; returns how many guilds will see it."""
        repo = str((payload.get("repository") or {}).get("full_name") or "").lower()
        if not repo:
            return 0
        if format_webhook(repo, event, payload) is None:
            return 0
        queued = 0
        for guild_id in await self.queue.guilds_tracking(repo):
            if await self.queue.enqueue(delivery_id, guild_id, repo, event, payload):
                queued += 1
        if queued:
            logger.info(
                "Queued GitHub %s delivery %s for %s in %d guild(s)",
                event,
                delivery_id,
                repo,
                queued,
            )
        return queued
