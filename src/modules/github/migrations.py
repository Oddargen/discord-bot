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
    Migration(
        version=2,
        statements="""
        CREATE TABLE IF NOT EXISTS github_deliveries (
            delivery_id TEXT NOT NULL,
            guild_id INTEGER NOT NULL,
            repo TEXT NOT NULL,
            event TEXT NOT NULL,
            payload TEXT NOT NULL,
            received_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (delivery_id, guild_id)
        );
        CREATE INDEX IF NOT EXISTS github_deliveries_pending
            ON github_deliveries (status, received_at);
        """,
    ),
    Migration(
        version=3,
        statements="""
        CREATE TABLE IF NOT EXISTS github_webhooks (
            repo TEXT PRIMARY KEY,
            hook_id INTEGER NOT NULL,
            secret TEXT NOT NULL,
            url TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """,
    ),
]
