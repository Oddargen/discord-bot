"""Database schema owned by the moderation module."""

from __future__ import annotations

from database import Migration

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
    Migration(
        version=2,
        statements="""
        ALTER TABLE moderation_warnings ADD COLUMN case_id INTEGER;

        CREATE TABLE IF NOT EXISTS moderation_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            case_number INTEGER NOT NULL,
            action TEXT NOT NULL,
            user_id INTEGER,
            moderator_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            warning_id INTEGER,
            metadata TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (guild_id, case_number)
        );

        CREATE INDEX IF NOT EXISTS idx_moderation_cases_guild_user
            ON moderation_cases (guild_id, user_id, case_number);

        CREATE TABLE IF NOT EXISTS moderation_lock_state (
            guild_id INTEGER NOT NULL,
            scope TEXT NOT NULL,
            lock_id TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (guild_id, scope)
        );

        CREATE TABLE IF NOT EXISTS moderation_lock_snapshots (
            lock_id TEXT NOT NULL,
            channel_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            target_type TEXT NOT NULL,
            existed INTEGER NOT NULL,
            allow INTEGER NOT NULL,
            deny INTEGER NOT NULL,
            PRIMARY KEY (lock_id, channel_id, target_id)
        );
        """,
    ),
]
