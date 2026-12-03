"""Remember which GitHub events were already posted."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from database import Database


class GitHubSeenRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def has_any(self, guild_id: int, repo: str) -> bool:
        row = await self.db.fetchone(
            "SELECT 1 FROM github_seen WHERE guild_id = ? AND repo = ? LIMIT 1",
            (guild_id, repo),
        )
        return row is not None

    async def seen(self, guild_id: int, repo: str, event_id: str) -> bool:
        row = await self.db.fetchone(
            """
            SELECT 1 FROM github_seen
            WHERE guild_id = ? AND repo = ? AND event_id = ?
            """,
            (guild_id, repo, event_id),
        )
        return row is not None

    async def mark(self, guild_id: int, repo: str, event_id: str, created_at: str) -> None:
        await self.db.execute(
            """
            INSERT OR IGNORE INTO github_seen (guild_id, repo, event_id, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, repo, event_id, created_at or datetime.now(UTC).isoformat()),
        )

    async def prune(self, guild_id: int, repo: str, days: int = 30) -> None:
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        await self.db.execute(
            """
            DELETE FROM github_seen
            WHERE guild_id = ? AND repo = ? AND created_at < ?
            """,
            (guild_id, repo, cutoff),
        )
