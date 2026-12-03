"""Database schema owned by the welcome module."""

from __future__ import annotations

from discord_bot.database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS welcome_config (
            guild_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        """,
    ),
]
