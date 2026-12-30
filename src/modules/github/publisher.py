"""Post queued GitHub deliveries to Discord, batched per channel."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import discord

from modules.github.formatter import format_webhook
from modules.github.queue import DROPPED, SENT, Delivery, GitHubDeliveryRepository

logger = logging.getLogger(__name__)

MAX_EMBEDS = 10


class Channel(Protocol):
    """The part of a Discord channel the publisher uses."""

    id: int

    async def send(self, *args: Any, **kwargs: Any) -> Any: ...


class GitHubPublisher:
    """Turn pending deliveries into as few Discord messages as possible.

    Discord rate limits are per channel and per route, so grouping several
    events into one message is what keeps a busy repository from flooding a
    channel with one request per event.
    """

    def __init__(
        self,
        queue: GitHubDeliveryRepository,
        resolve_channel: Callable[[int], Awaitable[Channel | None]],
        *,
        batch_size: int = MAX_EMBEDS,
        max_attempts: int = 5,
        limit: int = 200,
    ) -> None:
        self.queue = queue
        self.resolve_channel = resolve_channel
        self.batch_size = max(1, min(batch_size, MAX_EMBEDS))
        self.max_attempts = max(1, max_attempts)
        self.limit = limit

    async def flush(self) -> int:
        """Post everything pending; returns the number of messages sent."""
        deliveries = await self.queue.pending(self.limit)
        if not deliveries:
            return 0

        grouped: dict[int, list[Delivery]] = defaultdict(list)
        for delivery in deliveries:
            grouped[delivery.guild_id].append(delivery)

        posted = 0
        for guild_id, items in grouped.items():
            channel = await self.resolve_channel(guild_id)
            if channel is None:
                await self.queue.mark(items, DROPPED)
                logger.debug(
                    "Dropped %d GitHub delivery(ies) for guild %s: no channel", len(items), guild_id
                )
                continue
            for start in range(0, len(items), self.batch_size):
                posted += await self._post(channel, items[start : start + self.batch_size])
        return posted

    async def _post(self, channel: Channel, batch: list[Delivery]) -> int:
        embeds = [
            embed
            for embed in (format_webhook(item.repo, item.event, item.payload) for item in batch)
            if embed is not None
        ]
        if not embeds:
            await self.queue.mark(batch, SENT)
            return 0
        try:
            await channel.send(embeds=embeds)
        except discord.HTTPException:
            await self.queue.record_failure(batch, self.max_attempts)
            logger.warning(
                "Cannot post %d GitHub event(s) to channel %s",
                len(embeds),
                channel.id,
                exc_info=True,
            )
            return 0
        await self.queue.mark(batch, SENT)
        logger.info("Posted %d GitHub event(s) to channel %s", len(embeds), channel.id)
        return 1
