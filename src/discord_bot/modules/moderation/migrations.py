"""Database schema owned by the moderation module."""

from __future__ import annotations

from discord_bot.database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS moderation_config (
            guild_id INTEGER PRIMARY KEY,
            log_channel_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS moderation_warnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            moderator_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_moderation_warnings_guild_user
            ON moderation_warnings (guild_id, user_id);
        """,
    ),
]
