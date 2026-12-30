"""Queue of GitHub webhook deliveries waiting to be posted to Discord."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from database import Database

PENDING = "pending"
SENT = "sent"
DROPPED = "dropped"
FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Delivery:
    """One webhook delivery addressed to one guild."""

    delivery_id: str
    guild_id: int
    repo: str
    event: str
    payload: dict[str, Any]
    attempts: int = 0


class GitHubDeliveryRepository:
    """Store deliveries, fan them out per guild and track what was posted."""

    def __init__(self, database: Database) -> None:
        self.db = database

    async def guilds_tracking(self, repo: str) -> list[int]:
        """Guilds whose ``github_repos`` list contains ``repo``."""
        wanted = repo.lower()
        rows = await self.db.fetchall(
            "SELECT guild_id, value FROM guild_settings WHERE key = 'github_repos'"
        )
        guilds: list[int] = []
        for row in rows:
            tracked = {item.strip().lower() for item in str(row["value"]).split(",")}
            if wanted in tracked:
                guilds.append(int(row["guild_id"]))
        return guilds

    async def enqueue(
        self,
        delivery_id: str,
        guild_id: int,
        repo: str,
        event: str,
        payload: dict[str, Any],
    ) -> bool:
        """Queue one delivery for one guild; ``False`` when it is a redelivery."""
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO github_deliveries
                (delivery_id, guild_id, repo, event, payload, received_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                delivery_id,
                guild_id,
                repo,
                event,
                json.dumps(payload, separators=(",", ":")),
                datetime.now(UTC).isoformat(),
            ),
        )
        return cursor.rowcount > 0

    async def pending(self, limit: int = 200) -> list[Delivery]:
        rows = await self.db.fetchall(
            """
            SELECT delivery_id, guild_id, repo, event, payload, attempts
            FROM github_deliveries
            WHERE status = ?
            ORDER BY received_at, rowid
            LIMIT ?
            """,
            (PENDING, limit),
        )
        deliveries: list[Delivery] = []
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except ValueError:
                payload = {}
            deliveries.append(
                Delivery(
                    delivery_id=str(row["delivery_id"]),
                    guild_id=int(row["guild_id"]),
                    repo=str(row["repo"]),
                    event=str(row["event"]),
                    payload=payload if isinstance(payload, dict) else {},
                    attempts=int(row["attempts"]),
                )
            )
        return deliveries

    async def mark(self, deliveries: list[Delivery], status: str) -> None:
        await self.db.executemany(
            "UPDATE github_deliveries SET status = ? WHERE delivery_id = ? AND guild_id = ?",
            [(status, item.delivery_id, item.guild_id) for item in deliveries],
        )

    async def record_failure(self, deliveries: list[Delivery], max_attempts: int) -> None:
        """Count one failed attempt and give up once ``max_attempts`` is reached."""
        await self.db.executemany(
            """
            UPDATE github_deliveries
            SET attempts = attempts + 1,
                status = CASE WHEN attempts + 1 >= ? THEN ? ELSE ? END
            WHERE delivery_id = ? AND guild_id = ?
            """,
            [
                (max_attempts, FAILED, PENDING, item.delivery_id, item.guild_id)
                for item in deliveries
            ],
        )

    async def count(self, status: str = PENDING) -> int:
        return int(
            await self.db.fetchval(
                "SELECT COUNT(*) FROM github_deliveries WHERE status = ?", (status,)
            )
            or 0
        )

    async def last_received_at(self) -> str | None:
        value = await self.db.fetchval("SELECT MAX(received_at) FROM github_deliveries")
        return str(value) if value else None

    async def prune(self, days: int = 7) -> None:
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        await self.db.execute("DELETE FROM github_deliveries WHERE received_at < ?", (cutoff,))
