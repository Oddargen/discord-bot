"""Persistence for the extra server features."""

from __future__ import annotations

from datetime import datetime

from database import Database

LEVEL_BASE = 100


class AutoroleRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def add(self, guild_id: int, role_id: int) -> bool:
        cursor = await self.db.execute(
            "INSERT OR IGNORE INTO autoroles (guild_id, role_id) VALUES (?, ?)",
            (guild_id, role_id),
        )
        return cursor.rowcount > 0

    async def remove(self, guild_id: int, role_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM autoroles WHERE guild_id = ? AND role_id = ?",
            (guild_id, role_id),
        )
        return cursor.rowcount > 0

    async def list(self, guild_id: int) -> list[int]:
        rows = await self.db.fetchall(
            "SELECT role_id FROM autoroles WHERE guild_id = ? ORDER BY role_id",
            (guild_id,),
        )
        return [int(row["role_id"]) for row in rows]


class LevelingRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    @staticmethod
    def level_for(xp: int) -> int:
        return int((xp / LEVEL_BASE) ** 0.5)

    @staticmethod
    def xp_for_level(level: int) -> int:
        return LEVEL_BASE * level * level

    async def config(self, guild_id: int) -> dict[str, object]:
        row = await self.db.fetchone(
            "SELECT enabled, channel_id, reward_role_id FROM leveling_config WHERE guild_id = ?",
            (guild_id,),
        )
        if row is None:
            return {"enabled": False, "channel_id": None, "reward_role_id": None}
        return {
            "enabled": bool(row["enabled"]),
            "channel_id": row["channel_id"],
            "reward_role_id": row["reward_role_id"],
        }

    async def set_config(self, guild_id: int, **fields: object) -> None:
        allowed = {"enabled", "channel_id", "reward_role_id"}
        values = {key: value for key, value in fields.items() if key in allowed}
        await self.db.execute(
            "INSERT INTO leveling_config (guild_id) VALUES (?) ON CONFLICT(guild_id) DO NOTHING",
            (guild_id,),
        )
        if not values:
            return
        assignments = ", ".join(f"{key} = ?" for key in values)
        await self.db.execute(
            f"UPDATE leveling_config SET {assignments} WHERE guild_id = ?",
            (*values.values(), guild_id),
        )

    async def get(self, guild_id: int, user_id: int) -> dict[str, object]:
        row = await self.db.fetchone(
            "SELECT xp, level, last_xp_at FROM levels WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        if row is None:
            return {"xp": 0, "level": 0, "last_xp_at": None}
        return {
            "xp": int(row["xp"]),
            "level": int(row["level"]),
            "last_xp_at": row["last_xp_at"],
        }

    async def add_xp(
        self, guild_id: int, user_id: int, amount: int, now: str
    ) -> tuple[int, int, int]:
        current = await self.get(guild_id, user_id)
        old_level = int(current["level"])
        xp = int(current["xp"]) + amount
        new_level = self.level_for(xp)
        await self.db.execute(
            """
            INSERT INTO levels (guild_id, user_id, xp, level, last_xp_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(guild_id, user_id) DO UPDATE SET
                xp = excluded.xp,
                level = excluded.level,
                last_xp_at = excluded.last_xp_at
            """,
            (guild_id, user_id, xp, new_level, now),
        )
        return old_level, new_level, xp

    async def leaderboard(self, guild_id: int, limit: int = 10) -> list[dict[str, int]]:
        rows = await self.db.fetchall(
            "SELECT user_id, xp, level FROM levels WHERE guild_id = ? ORDER BY xp DESC LIMIT ?",
            (guild_id, limit),
        )
        return [
            {
                "user_id": int(row["user_id"]),
                "xp": int(row["xp"]),
                "level": int(row["level"]),
            }
            for row in rows
        ]

    async def rank(self, guild_id: int, user_id: int) -> int:
        xp = await self.db.fetchval(
            "SELECT xp FROM levels WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        if xp is None:
            return 0
        higher = await self.db.fetchval(
            "SELECT COUNT(*) FROM levels WHERE guild_id = ? AND xp > ?",
            (guild_id, xp),
        )
        return int(higher or 0) + 1


class SuggestionRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def create(
        self,
        guild_id: int,
        message_id: int,
        channel_id: int,
        author_id: int,
        text: str,
    ) -> None:
        await self.db.execute(
            "INSERT INTO suggestions "
            "(guild_id, message_id, channel_id, author_id, text) "
            "VALUES (?, ?, ?, ?, ?)",
            (guild_id, message_id, channel_id, author_id, text),
        )

    async def get(self, guild_id: int, message_id: int) -> dict[str, object] | None:
        row = await self.db.fetchone(
            "SELECT * FROM suggestions WHERE guild_id = ? AND message_id = ?",
            (guild_id, message_id),
        )
        if row is None:
            return None
        return {
            "guild_id": int(row["guild_id"]),
            "message_id": int(row["message_id"]),
            "channel_id": int(row["channel_id"]),
            "author_id": int(row["author_id"]),
            "text": str(row["text"]),
            "status": str(row["status"]),
            "upvotes": int(row["upvotes"]),
            "downvotes": int(row["downvotes"]),
        }

    async def set_status(self, guild_id: int, message_id: int, status: str) -> bool:
        cursor = await self.db.execute(
            "UPDATE suggestions SET status = ? WHERE guild_id = ? AND message_id = ?",
            (status, guild_id, message_id),
        )
        return cursor.rowcount > 0

    async def vote(
        self, guild_id: int, message_id: int, user_id: int, value: int
    ) -> tuple[int, int]:
        existing = await self.db.fetchone(
            "SELECT value FROM suggestion_votes "
            "WHERE guild_id = ? AND message_id = ? AND user_id = ?",
            (guild_id, message_id, user_id),
        )
        if existing is None:
            await self.db.execute(
                "INSERT INTO suggestion_votes "
                "(guild_id, message_id, user_id, value) VALUES (?, ?, ?, ?)",
                (guild_id, message_id, user_id, value),
            )
            delta_up = 1 if value == 1 else 0
            delta_down = 1 if value == -1 else 0
        elif int(existing["value"]) == value:
            await self.db.execute(
                "DELETE FROM suggestion_votes "
                "WHERE guild_id = ? AND message_id = ? AND user_id = ?",
                (guild_id, message_id, user_id),
            )
            delta_up = -1 if value == 1 else 0
            delta_down = -1 if value == -1 else 0
        else:
            await self.db.execute(
                "UPDATE suggestion_votes SET value = ? "
                "WHERE guild_id = ? AND message_id = ? AND user_id = ?",
                (value, guild_id, message_id, user_id),
            )
            delta_up = 1 if value == 1 else -1
            delta_down = 1 if value == -1 else -1

        await self.db.execute(
            "UPDATE suggestions SET "
            "upvotes = MAX(0, upvotes + ?), "
            "downvotes = MAX(0, downvotes + ?) "
            "WHERE guild_id = ? AND message_id = ?",
            (delta_up, delta_down, guild_id, message_id),
        )
        row = await self.db.fetchone(
            "SELECT upvotes, downvotes FROM suggestions WHERE guild_id = ? AND message_id = ?",
            (guild_id, message_id),
        )
        if row is None:
            return 0, 0
        return int(row["upvotes"]), int(row["downvotes"])


class ReminderRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def create(
        self,
        user_id: int,
        guild_id: int | None,
        channel_id: int,
        text: str,
        remind_at: datetime,
    ) -> int:
        cursor = await self.db.execute(
            "INSERT INTO reminders (user_id, guild_id, channel_id, text, remind_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, guild_id, channel_id, text, remind_at.isoformat()),
        )
        return int(cursor.lastrowid or 0)

    async def list(self, user_id: int) -> list[dict[str, object]]:
        rows = await self.db.fetchall(
            "SELECT * FROM reminders WHERE user_id = ? ORDER BY remind_at",
            (user_id,),
        )
        return [dict(row) for row in rows]

    async def delete(self, reminder_id: int, user_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM reminders WHERE id = ? AND user_id = ?",
            (reminder_id, user_id),
        )
        return cursor.rowcount > 0

    async def due(self, now: str) -> list[dict[str, object]]:
        rows = await self.db.fetchall(
            "SELECT * FROM reminders WHERE remind_at <= ? ORDER BY remind_at",
            (now,),
        )
        return [dict(row) for row in rows]

    async def delete_id(self, reminder_id: int) -> None:
        await self.db.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))


class ReactionRoleRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def add(
        self,
        guild_id: int,
        message_id: int,
        channel_id: int,
        emoji: str,
        role_id: int,
    ) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO reaction_roles "
            "(guild_id, message_id, channel_id, emoji, role_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (guild_id, message_id, channel_id, emoji, role_id),
        )

    async def remove(self, guild_id: int, message_id: int, emoji: str) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM reaction_roles WHERE guild_id = ? AND message_id = ? AND emoji = ?",
            (guild_id, message_id, emoji),
        )
        return cursor.rowcount > 0

    async def get(self, guild_id: int, message_id: int, emoji: str) -> dict[str, object] | None:
        row = await self.db.fetchone(
            "SELECT * FROM reaction_roles WHERE guild_id = ? AND message_id = ? AND emoji = ?",
            (guild_id, message_id, emoji),
        )
        if row is None:
            return None
        return {
            "guild_id": int(row["guild_id"]),
            "message_id": int(row["message_id"]),
            "channel_id": int(row["channel_id"]),
            "emoji": str(row["emoji"]),
            "role_id": int(row["role_id"]),
        }

    async def list(self, guild_id: int) -> list[dict[str, object]]:
        rows = await self.db.fetchall(
            "SELECT * FROM reaction_roles WHERE guild_id = ? "
            "ORDER BY channel_id, message_id, emoji",
            (guild_id,),
        )
        return [
            {
                "channel_id": int(row["channel_id"]),
                "message_id": int(row["message_id"]),
                "emoji": str(row["emoji"]),
                "role_id": int(row["role_id"]),
            }
            for row in rows
        ]


class GiveawayRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def create(
        self,
        guild_id: int,
        message_id: int,
        channel_id: int,
        prize: str,
        winners: int,
        host_id: int,
        ends_at: datetime,
    ) -> None:
        await self.db.execute(
            "INSERT INTO giveaways "
            "(guild_id, message_id, channel_id, prize, winners, host_id, ends_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (guild_id, message_id, channel_id, prize, winners, host_id, ends_at.isoformat()),
        )

    async def get(self, guild_id: int, message_id: int) -> dict[str, object] | None:
        row = await self.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (guild_id, message_id),
        )
        if row is None:
            return None
        return {
            "guild_id": int(row["guild_id"]),
            "message_id": int(row["message_id"]),
            "channel_id": int(row["channel_id"]),
            "prize": str(row["prize"]),
            "winners": int(row["winners"]),
            "host_id": int(row["host_id"]),
            "ends_at": str(row["ends_at"]),
            "ended": bool(row["ended"]),
        }

    async def set_ended(self, guild_id: int, message_id: int) -> None:
        await self.db.execute(
            "UPDATE giveaways SET ended = 1 WHERE guild_id = ? AND message_id = ?",
            (guild_id, message_id),
        )

    async def enter(self, guild_id: int, message_id: int, user_id: int) -> bool:
        cursor = await self.db.execute(
            "INSERT OR IGNORE INTO giveaway_entries "
            "(guild_id, message_id, user_id) VALUES (?, ?, ?)",
            (guild_id, message_id, user_id),
        )
        return cursor.rowcount > 0

    async def entries(self, guild_id: int, message_id: int) -> list[int]:
        rows = await self.db.fetchall(
            "SELECT user_id FROM giveaway_entries "
            "WHERE guild_id = ? AND message_id = ? ORDER BY user_id",
            (guild_id, message_id),
        )
        return [int(row["user_id"]) for row in rows]

    async def due(self, now: str) -> list[dict[str, object]]:
        rows = await self.db.fetchall(
            "SELECT * FROM giveaways WHERE ended = 0 AND ends_at <= ? ORDER BY ends_at",
            (now,),
        )
        return [dict(row) for row in rows]
