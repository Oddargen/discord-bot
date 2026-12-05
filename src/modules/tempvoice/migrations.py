"""Database schema owned by the tempvoice module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS tempvoice_channels (
            channel_id INTEGER PRIMARY KEY,
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_tempvoice_guild
            ON tempvoice_channels (guild_id);
        """,
    ),
]
