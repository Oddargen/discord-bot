"""Database schema owned by the GitHub feed module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS github_seen (
            guild_id INTEGER NOT NULL,
            repo TEXT NOT NULL,
            event_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, repo, event_id)
        );
        """,
    ),
]
