"""Persistence for server tags (reusable snippets)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from discord_bot.database import Database


@dataclass(frozen=True, slots=True)
class Tag:
    name: str
    content: str
    owner_id: int
    uses: int
    created_at: datetime


class TagRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def create(self, guild_id: int, name: str, content: str, owner_id: int) -> bool:
        """Create a tag. Returns False when the name is already taken."""
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO tags (guild_id, name, content, owner_id, uses, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (guild_id, name, content, owner_id, datetime.now(UTC).isoformat()),
        )
        return cursor.rowcount > 0

    async def get(self, guild_id: int, name: str) -> Tag | None:
        row = await self.db.fetchone(
            """
            SELECT name, content, owner_id, uses, created_at
            FROM tags WHERE guild_id = ? AND name = ?
            """,
            (guild_id, name),
        )
        if row is None:
            return None
        return Tag(
            name=row["name"],
            content=row["content"],
            owner_id=row["owner_id"],
            uses=row["uses"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    async def increment_uses(self, guild_id: int, name: str) -> None:
        await self.db.execute(
            "UPDATE tags SET uses = uses + 1 WHERE guild_id = ? AND name = ?",
            (guild_id, name),
        )

    async def delete(self, guild_id: int, name: str) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM tags WHERE guild_id = ? AND name = ?", (guild_id, name)
        )
        return cursor.rowcount > 0

    async def list_tags(self, guild_id: int) -> list[Tag]:
        rows = await self.db.fetchall(
            """
            SELECT name, content, owner_id, uses, created_at
            FROM tags WHERE guild_id = ? ORDER BY name
            """,
            (guild_id,),
        )
        return [
            Tag(
                name=row["name"],
                content=row["content"],
                owner_id=row["owner_id"],
                uses=row["uses"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    async def search_names(self, guild_id: int, query: str, *, limit: int = 25) -> list[str]:
        rows = await self.db.fetchall(
            """
            SELECT name FROM tags
            WHERE guild_id = ? AND name LIKE ?
            ORDER BY name LIMIT ?
            """,
            (guild_id, f"%{query.lower()}%", limit),
        )
        return [row["name"] for row in rows]
