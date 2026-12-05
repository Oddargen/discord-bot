"""Persistence for moderation settings, warnings, cases and lockdowns."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from database import Database


@dataclass(frozen=True, slots=True)
class Warning:
    id: int
    guild_id: int
    user_id: int
    moderator_id: int
    reason: str
    created_at: datetime
    case_number: int | None = None


@dataclass(frozen=True, slots=True)
class Case:
    id: int
    guild_id: int
    case_number: int
    action: str
    user_id: int | None
    moderator_id: int
    reason: str
    warning_id: int | None
    metadata: dict | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class LockState:
    guild_id: int
    scope: str
    lock_id: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class LockSnapshot:
    lock_id: str
    channel_id: int
    target_id: int
    target_type: str
    existed: bool
    allow: int
    deny: int


class ModerationRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def get_log_channel(self, guild_id: int) -> int | None:
        row = await self.db.fetchone(
            "SELECT log_channel_id FROM moderation_config WHERE guild_id = ?", (guild_id,)
        )
        if row is None or row["log_channel_id"] is None:
            return None
        return int(row["log_channel_id"])

    async def set_log_channel(self, guild_id: int, channel_id: int | None) -> None:
        await self.db.execute(
            """
            INSERT INTO moderation_config (guild_id, log_channel_id) VALUES (?, ?)
            ON CONFLICT(guild_id) DO UPDATE SET log_channel_id = excluded.log_channel_id
            """,
            (guild_id, channel_id),
        )

    async def add_warning(
        self,
        guild_id: int,
        user_id: int,
        moderator_id: int,
        reason: str,
        *,
        case_id: int | None = None,
    ) -> int:
        cursor = await self.db.execute(
            """
            INSERT INTO moderation_warnings
                (guild_id, user_id, moderator_id, reason, created_at, case_id)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                user_id,
                moderator_id,
                reason,
                datetime.now(UTC).isoformat(),
                case_id,
            ),
        )
        return int(cursor.lastrowid or 0)

    async def list_warnings(self, guild_id: int, user_id: int, *, limit: int = 10) -> list[Warning]:
        rows = await self.db.fetchall(
            """
            SELECT w.id, w.guild_id, w.user_id, w.moderator_id, w.reason,
                   w.created_at, c.case_number
            FROM moderation_warnings AS w
            LEFT JOIN moderation_cases AS c ON c.id = w.case_id
            WHERE w.guild_id = ? AND w.user_id = ?
            ORDER BY w.id DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [
            Warning(
                id=row["id"],
                guild_id=row["guild_id"],
                user_id=row["user_id"],
                moderator_id=row["moderator_id"],
                reason=row["reason"],
                created_at=datetime.fromisoformat(row["created_at"]),
                case_number=row["case_number"],
            )
            for row in rows
        ]

    async def count_warnings(self, guild_id: int, user_id: int) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM moderation_warnings WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return int(value or 0)

    async def clear_warnings(self, guild_id: int, user_id: int) -> int:
        cursor = await self.db.execute(
            "DELETE FROM moderation_warnings WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return cursor.rowcount

    async def add_case(
        self,
        guild_id: int,
        action: str,
        user_id: int | None,
        moderator_id: int,
        reason: str,
        *,
        warning_id: int | None = None,
        metadata: dict | None = None,
    ) -> Case:
        created_at = datetime.now(UTC)
        async with self.db.transaction() as connection:
            cursor = await connection.execute(
                "SELECT COALESCE(MAX(case_number), 0) + 1 FROM moderation_cases WHERE guild_id = ?",
                (guild_id,),
            )
            case_number = int((await cursor.fetchone())[0])
            await cursor.close()
            cursor = await connection.execute(
                """
                INSERT INTO moderation_cases
                    (guild_id, case_number, action, user_id, moderator_id, reason,
                     warning_id, metadata, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    guild_id,
                    case_number,
                    action,
                    user_id,
                    moderator_id,
                    reason,
                    warning_id,
                    json.dumps(metadata, ensure_ascii=False) if metadata else None,
                    created_at.isoformat(),
                ),
            )
            case_id = int(cursor.lastrowid or 0)
            await cursor.close()
        return Case(
            id=case_id,
            guild_id=guild_id,
            case_number=case_number,
            action=action,
            user_id=user_id,
            moderator_id=moderator_id,
            reason=reason,
            warning_id=warning_id,
            metadata=metadata,
            created_at=created_at,
        )

    async def link_warning_case(self, warning_id: int, case_id: int) -> None:
        async with self.db.transaction() as connection:
            await connection.execute(
                "UPDATE moderation_warnings SET case_id = ? WHERE id = ?",
                (case_id, warning_id),
            )
            await connection.execute(
                "UPDATE moderation_cases SET warning_id = ? WHERE id = ?",
                (warning_id, case_id),
            )

    async def get_case(self, guild_id: int, case_number: int) -> Case | None:
        row = await self.db.fetchone(
            "SELECT * FROM moderation_cases WHERE guild_id = ? AND case_number = ?",
            (guild_id, case_number),
        )
        return self._case(row) if row is not None else None

    async def list_cases(
        self,
        guild_id: int,
        *,
        user_id: int | None = None,
        limit: int = 10,
    ) -> list[Case]:
        if user_id is None:
            rows = await self.db.fetchall(
                """
                SELECT * FROM moderation_cases
                WHERE guild_id = ?
                ORDER BY case_number DESC
                LIMIT ?
                """,
                (guild_id, limit),
            )
        else:
            rows = await self.db.fetchall(
                """
                SELECT * FROM moderation_cases
                WHERE guild_id = ? AND user_id = ?
                ORDER BY case_number DESC
                LIMIT ?
                """,
                (guild_id, user_id, limit),
            )
        return [self._case(row) for row in rows]

    async def set_case_reason(self, guild_id: int, case_number: int, reason: str) -> bool:
        async with self.db.transaction() as connection:
            cursor = await connection.execute(
                "SELECT id, warning_id FROM moderation_cases "
                "WHERE guild_id = ? AND case_number = ?",
                (guild_id, case_number),
            )
            row = await cursor.fetchone()
            await cursor.close()
            if row is None:
                return False
            await connection.execute(
                "UPDATE moderation_cases SET reason = ? WHERE id = ?",
                (reason, row["id"]),
            )
            if row["warning_id"] is not None:
                await connection.execute(
                    "UPDATE moderation_warnings SET reason = ? WHERE id = ?",
                    (reason, row["warning_id"]),
                )
        return True

    async def get_lock_state(self, guild_id: int, scope: str) -> LockState | None:
        row = await self.db.fetchone(
            "SELECT * FROM moderation_lock_state WHERE guild_id = ? AND scope = ?",
            (guild_id, scope),
        )
        if row is None:
            return None
        return LockState(
            guild_id=int(row["guild_id"]),
            scope=str(row["scope"]),
            lock_id=str(row["lock_id"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    async def save_lock(
        self,
        guild_id: int,
        scope: str,
        lock_id: str,
        snapshots: list[LockSnapshot],
    ) -> None:
        async with self.db.transaction() as connection:
            await connection.execute(
                """
                INSERT INTO moderation_lock_state (guild_id, scope, lock_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (guild_id, scope, lock_id, datetime.now(UTC).isoformat()),
            )
            await connection.executemany(
                """
                INSERT INTO moderation_lock_snapshots
                    (lock_id, channel_id, target_id, target_type, existed, allow, deny)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        snapshot.lock_id,
                        snapshot.channel_id,
                        snapshot.target_id,
                        snapshot.target_type,
                        int(snapshot.existed),
                        snapshot.allow,
                        snapshot.deny,
                    )
                    for snapshot in snapshots
                ],
            )

    async def get_lock_snapshots(self, lock_id: str) -> list[LockSnapshot]:
        rows = await self.db.fetchall(
            "SELECT * FROM moderation_lock_snapshots WHERE lock_id = ?", (lock_id,)
        )
        return [
            LockSnapshot(
                lock_id=str(row["lock_id"]),
                channel_id=int(row["channel_id"]),
                target_id=int(row["target_id"]),
                target_type=str(row["target_type"]),
                existed=bool(row["existed"]),
                allow=int(row["allow"]),
                deny=int(row["deny"]),
            )
            for row in rows
        ]

    async def delete_lock(self, guild_id: int, scope: str, lock_id: str) -> None:
        async with self.db.transaction() as connection:
            await connection.execute(
                "DELETE FROM moderation_lock_snapshots WHERE lock_id = ?", (lock_id,)
            )
            await connection.execute(
                "DELETE FROM moderation_lock_state WHERE guild_id = ? AND scope = ?",
                (guild_id, scope),
            )

    @staticmethod
    def _case(row: object) -> Case:
        data = dict(row)  # type: ignore[arg-type]
        metadata = json.loads(data["metadata"]) if data["metadata"] else None
        return Case(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            case_number=int(data["case_number"]),
            action=str(data["action"]),
            user_id=int(data["user_id"]) if data["user_id"] is not None else None,
            moderator_id=int(data["moderator_id"]),
            reason=str(data["reason"]),
            warning_id=int(data["warning_id"]) if data["warning_id"] is not None else None,
            metadata=metadata,
            created_at=datetime.fromisoformat(data["created_at"]),
        )
