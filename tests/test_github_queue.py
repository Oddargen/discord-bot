"""Delivery queue and batched Discord posting."""

from __future__ import annotations

import discord

from guild_settings import GuildSettings
from modules.github.migrations import MIGRATIONS
from modules.github.publisher import GitHubPublisher
from modules.github.queue import (
    DROPPED,
    FAILED,
    PENDING,
    SENT,
    GitHubDeliveryRepository,
)


def release_payload(tag: str = "v1.0.0") -> dict:
    return {
        "action": "published",
        "sender": {"login": "octo"},
        "repository": {"full_name": "o/r"},
        "release": {"tag_name": tag, "name": tag, "html_url": f"https://x/{tag}"},
    }


class FakeResponse:
    status = 500
    reason = "Internal Server Error"


class FakeChannel:
    def __init__(self, channel_id: int = 10, *, failing: bool = False) -> None:
        self.id = channel_id
        self.failing = failing
        self.messages: list[list[discord.Embed]] = []

    async def send(self, *args: object, **kwargs: object) -> None:
        if self.failing:
            raise discord.HTTPException(FakeResponse(), "boom")
        self.messages.append(list(kwargs["embeds"]))


async def migrated(database) -> GitHubDeliveryRepository:
    await database.migrate("github", MIGRATIONS)
    return GitHubDeliveryRepository(database)


async def test_enqueue_dedupes_redeliveries(database) -> None:
    queue = await migrated(database)
    assert await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    assert not await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    assert await queue.count(PENDING) == 1
    assert await queue.last_received_at() is not None


async def test_pending_keeps_arrival_order(database) -> None:
    queue = await migrated(database)
    for index in range(3):
        await queue.enqueue(f"d{index}", 1, "o/r", "release", release_payload(f"v{index}"))
    pending = await queue.pending()
    assert [item.delivery_id for item in pending] == ["d0", "d1", "d2"]
    assert pending[0].payload["release"]["tag_name"] == "v0"


async def test_guilds_tracking(database) -> None:
    queue = await migrated(database)
    settings = GuildSettings(database)
    await settings.ensure_schema()
    await settings.set(1, "github_repos", "o/r, other/x")
    await settings.set(2, "github_repos", "Other/X")
    await settings.set(3, "github_repos", "someone/else")
    assert sorted(await queue.guilds_tracking("o/r")) == [1]
    assert sorted(await queue.guilds_tracking("other/x")) == [1, 2]


async def test_record_failure_gives_up(database) -> None:
    queue = await migrated(database)
    await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    pending = await queue.pending()
    await queue.record_failure(pending, 2)
    assert await queue.count(PENDING) == 1
    await queue.record_failure(await queue.pending(), 2)
    assert await queue.count(PENDING) == 0
    assert await queue.count(FAILED) == 1


async def test_publisher_batches_into_one_message_per_ten(database) -> None:
    queue = await migrated(database)
    for index in range(12):
        await queue.enqueue(f"d{index}", 1, "o/r", "release", release_payload(f"v{index}"))
    channel = FakeChannel()
    publisher = GitHubPublisher(queue, lambda guild_id: _channel(channel))

    assert await publisher.flush() == 2
    assert [len(message) for message in channel.messages] == [10, 2]
    assert await queue.count(PENDING) == 0
    assert await queue.count(SENT) == 12


async def test_publisher_groups_per_guild(database) -> None:
    queue = await migrated(database)
    await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    await queue.enqueue("d2", 2, "o/r", "release", release_payload())
    first, second = FakeChannel(10), FakeChannel(20)
    channels = {1: first, 2: second}
    publisher = GitHubPublisher(queue, lambda guild_id: _channel(channels.get(guild_id)))

    assert await publisher.flush() == 2
    assert len(first.messages) == 1
    assert len(second.messages) == 1


async def test_publisher_drops_deliveries_without_channel(database) -> None:
    queue = await migrated(database)
    await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    publisher = GitHubPublisher(queue, lambda guild_id: _channel(None))

    assert await publisher.flush() == 0
    assert await queue.count(PENDING) == 0
    assert await queue.count(DROPPED) == 1


async def test_publisher_retries_then_gives_up(database) -> None:
    queue = await migrated(database)
    await queue.enqueue("d1", 1, "o/r", "release", release_payload())
    channel = FakeChannel(failing=True)
    publisher = GitHubPublisher(queue, lambda guild_id: _channel(channel), max_attempts=2)

    assert await publisher.flush() == 0
    assert await queue.count(PENDING) == 1
    assert await publisher.flush() == 0
    assert await queue.count(PENDING) == 0
    assert await queue.count(FAILED) == 1


async def test_publisher_skips_unformattable_payloads(database) -> None:
    queue = await migrated(database)
    await queue.enqueue("d1", 1, "o/r", "watch", {"action": "started"})
    channel = FakeChannel()
    publisher = GitHubPublisher(queue, lambda guild_id: _channel(channel))

    assert await publisher.flush() == 0
    assert channel.messages == []
    assert await queue.count(SENT) == 1


async def _channel(channel: FakeChannel | None) -> FakeChannel | None:
    return channel
