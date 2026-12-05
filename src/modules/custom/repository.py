"""Persistence and matching for custom commands and autoresponders."""

from __future__ import annotations

from dataclasses import dataclass

from database import Database


@dataclass(frozen=True, slots=True)
class CustomCommand:
    id: int
    guild_id: int
    name: str
    response: str
    created_by: int | None
    created_at: str


@dataclass(frozen=True, slots=True)
class Autoresponder:
    id: int
    guild_id: int
    trigger: str
    match_type: str
    response: str
    enabled: bool
    created_by: int | None
    created_at: str


def matches(match_type: str, trigger: str, content: str) -> bool:
    trigger = trigger.strip().casefold()
    content = content.strip().casefold()
    if not trigger or not content:
        return False
    if match_type == "exact":
        return content == trigger
    if match_type == "startswith":
        return content.startswith(trigger)
    return trigger in content


class CustomRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def add_command(self, guild_id: int, name: str, response: str, created_by: int) -> bool:
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO custom_commands (guild_id, name, response, created_by)
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, name, response, created_by),
        )
        return cursor.rowcount > 0

    async def get_command(self, guild_id: int, name: str) -> CustomCommand | None:
        row = await self.db.fetchone(
            """
            SELECT id, guild_id, name, response, created_by, created_at
            FROM custom_commands WHERE guild_id = ? AND name = ?
            """,
            (guild_id, name),
        )
        return self._command(row)

    async def remove_command(self, guild_id: int, name: str) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM custom_commands WHERE guild_id = ? AND name = ?",
            (guild_id, name),
        )
        return cursor.rowcount > 0

    async def list_commands(self, guild_id: int) -> list[CustomCommand]:
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, name, response, created_by, created_at
            FROM custom_commands WHERE guild_id = ? ORDER BY name
            """,
            (guild_id,),
        )
        return [command for row in rows if (command := self._command(row)) is not None]

    async def add_autoresponder(
        self,
        guild_id: int,
        trigger: str,
        match_type: str,
        response: str,
        created_by: int,
    ) -> int:
        value = await self.db.fetchval(
            """
            INSERT INTO autoresponders
                (guild_id, trigger, match_type, response, created_by)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (guild_id, trigger, match_type, response, created_by),
        )
        return int(value)

    async def remove_autoresponder(self, guild_id: int, rule_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM autoresponders WHERE guild_id = ? AND id = ?",
            (guild_id, rule_id),
        )
        return cursor.rowcount > 0

    async def list_autoresponders(self, guild_id: int) -> list[Autoresponder]:
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, trigger, match_type, response, enabled,
                   created_by, created_at
            FROM autoresponders WHERE guild_id = ? ORDER BY id
            """,
            (guild_id,),
        )
        return [rule for row in rows if (rule := self._autoresponder(row)) is not None]

    @staticmethod
    def _command(row: object) -> CustomCommand | None:
        if row is None:
            return None
        data = dict(row)  # type: ignore[arg-type]
        return CustomCommand(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            name=str(data["name"]),
            response=str(data["response"]),
            created_by=int(data["created_by"]) if data["created_by"] is not None else None,
            created_at=str(data["created_at"]),
        )

    @staticmethod
    def _autoresponder(row: object) -> Autoresponder | None:
        if row is None:
            return None
        data = dict(row)  # type: ignore[arg-type]
        return Autoresponder(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            trigger=str(data["trigger"]),
            match_type=str(data["match_type"]),
            response=str(data["response"]),
            enabled=bool(data["enabled"]),
            created_by=int(data["created_by"]) if data["created_by"] is not None else None,
            created_at=str(data["created_at"]),
        )
