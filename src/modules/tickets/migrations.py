"""Database schema owned by the tickets module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            number INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            claimed_by INTEGER,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            closed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS ticket_counters (
            guild_id INTEGER PRIMARY KEY,
            next_number INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_tickets_guild_status
            ON tickets (guild_id, status);
        """,
    ),
    Migration(
        version=2,
        statements="""
        ALTER TABLE tickets ADD COLUMN closed_by INTEGER;
        ALTER TABLE tickets ADD COLUMN form_data TEXT;
        CREATE TABLE IF NOT EXISTS ticket_form_questions (
            guild_id INTEGER NOT NULL,
            position INTEGER NOT NULL,
            label TEXT NOT NULL,
            placeholder TEXT,
            required INTEGER NOT NULL DEFAULT 1,
            paragraph INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, position)
        );
        """,
    ),
]
