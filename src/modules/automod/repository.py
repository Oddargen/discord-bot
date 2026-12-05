"""Persistence for per-server automod settings and exemptions."""

from __future__ import annotations

from dataclasses import dataclass, replace

from database import Database

BOOL_FIELDS = {
    "enabled",
    "spam_enabled",
    "invites_enabled",
    "links_enabled",
    "mentions_enabled",
    "caps_enabled",
    "raid_mode",
}
INT_FIELDS = {
    "log_channel_id",
    "spam_limit",
    "spam_window",
    "mention_limit",
    "caps_percent",
    "caps_min_length",
    "raid_account_age_days",
}
ALL_FIELDS = tuple(sorted(BOOL_FIELDS | INT_FIELDS))


@dataclass(frozen=True, slots=True)
class AutomodConfig:
    guild_id: int
    enabled: bool = False
    log_channel_id: int | None = None
    spam_enabled: bool = True
    spam_limit: int = 5
    spam_window: int = 5
    invites_enabled: bool = True
    links_enabled: bool = False
    mentions_enabled: bool = True
    mention_limit: int = 6
    caps_enabled: bool = True
    caps_percent: int = 70
    caps_min_length: int = 12
    raid_mode: bool = False
    raid_account_age_days: int = 7

    def effective(self) -> AutomodConfig:
        """Raid mode tightens limits without mutating the saved settings."""
        if not self.raid_mode:
            return self
        return replace(
            self,
            spam_enabled=True,
            spam_limit=min(self.spam_limit, 3),
            invites_enabled=True,
            mentions_enabled=True,
            mention_limit=min(self.mention_limit, 3),
            caps_enabled=True,
            caps_percent=min(self.caps_percent, 60),
        )


class AutomodRepository:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def get(self, guild_id: int) -> AutomodConfig:
        row = await self.db.fetchone("SELECT * FROM automod_config WHERE guild_id = ?", (guild_id,))
        if row is None:
            return AutomodConfig(guild_id=guild_id)
        data = dict(row)
        values: dict[str, object] = {"guild_id": guild_id}
        for field in BOOL_FIELDS:
            values[field] = bool(data[field])
        for field in INT_FIELDS:
            values[field] = data[field]
        return AutomodConfig(**values)  # type: ignore[arg-type]

    async def update(self, guild_id: int, **changes: object) -> AutomodConfig:
        unknown = set(changes) - set(ALL_FIELDS)
        if unknown:
            raise ValueError(f"Unknown automod field(s): {', '.join(sorted(unknown))}")
        current = await self.get(guild_id)
        values = {field: getattr(current, field) for field in ALL_FIELDS}
        values.update(changes)
        columns = ", ".join(["guild_id", *ALL_FIELDS])
        placeholders = ", ".join("?" for _ in range(len(ALL_FIELDS) + 1))
        updates = ", ".join(f"{field} = excluded.{field}" for field in ALL_FIELDS)
        await self.db.execute(
            f"""
            INSERT INTO automod_config ({columns}) VALUES ({placeholders})
            ON CONFLICT(guild_id) DO UPDATE SET {updates}
            """,
            (
                guild_id,
                *(
                    int(values[field]) if field in BOOL_FIELDS else values[field]
                    for field in ALL_FIELDS
                ),
            ),
        )
        return await self.get(guild_id)

    async def add_exempt_channel(self, guild_id: int, channel_id: int) -> bool:
        cursor = await self.db.execute(
            "INSERT OR IGNORE INTO automod_exempt_channels (guild_id, channel_id) VALUES (?, ?)",
            (guild_id, channel_id),
        )
        return cursor.rowcount > 0

    async def remove_exempt_channel(self, guild_id: int, channel_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM automod_exempt_channels WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        )
        return cursor.rowcount > 0

    async def list_exempt_channels(self, guild_id: int) -> list[int]:
        rows = await self.db.fetchall(
            "SELECT channel_id FROM automod_exempt_channels WHERE guild_id = ? ORDER BY channel_id",
            (guild_id,),
        )
        return [int(row["channel_id"]) for row in rows]

    async def add_exempt_role(self, guild_id: int, role_id: int) -> bool:
        cursor = await self.db.execute(
            "INSERT OR IGNORE INTO automod_exempt_roles (guild_id, role_id) VALUES (?, ?)",
            (guild_id, role_id),
        )
        return cursor.rowcount > 0

    async def remove_exempt_role(self, guild_id: int, role_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM automod_exempt_roles WHERE guild_id = ? AND role_id = ?",
            (guild_id, role_id),
        )
        return cursor.rowcount > 0

    async def list_exempt_roles(self, guild_id: int) -> list[int]:
        rows = await self.db.fetchall(
            "SELECT role_id FROM automod_exempt_roles WHERE guild_id = ? ORDER BY role_id",
            (guild_id,),
        )
        return [int(row["role_id"]) for row in rows]
