"""Database schema owned by the stats module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS stats_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            members INTEGER NOT NULL,
            text_channels INTEGER NOT NULL DEFAULT 0,
            voice_channels INTEGER NOT NULL DEFAULT 0,
            roles INTEGER NOT NULL DEFAULT 0,
            boosts INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_stats_snapshots_guild_time
            ON stats_snapshots (guild_id, captured_at);
        """,
    ),
]
