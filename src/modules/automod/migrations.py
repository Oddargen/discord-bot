"""Database schema owned by the automod module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS automod_config (
            guild_id INTEGER PRIMARY KEY,
            enabled INTEGER NOT NULL DEFAULT 0,
            log_channel_id INTEGER,
            spam_enabled INTEGER NOT NULL DEFAULT 1,
            spam_limit INTEGER NOT NULL DEFAULT 5,
            spam_window INTEGER NOT NULL DEFAULT 5,
            invites_enabled INTEGER NOT NULL DEFAULT 1,
            links_enabled INTEGER NOT NULL DEFAULT 0,
            mentions_enabled INTEGER NOT NULL DEFAULT 1,
            mention_limit INTEGER NOT NULL DEFAULT 6,
            caps_enabled INTEGER NOT NULL DEFAULT 1,
            caps_percent INTEGER NOT NULL DEFAULT 70,
            caps_min_length INTEGER NOT NULL DEFAULT 12,
            raid_mode INTEGER NOT NULL DEFAULT 0,
            raid_account_age_days INTEGER NOT NULL DEFAULT 7
        );

        CREATE TABLE IF NOT EXISTS automod_exempt_channels (
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, channel_id)
        );

        CREATE TABLE IF NOT EXISTS automod_exempt_roles (
            guild_id INTEGER NOT NULL,
            role_id INTEGER NOT NULL,
            PRIMARY KEY (guild_id, role_id)
        );
        """,
    ),
]
