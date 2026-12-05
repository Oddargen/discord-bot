"""Database schema owned by the welcome module."""

from __future__ import annotations

from database import Migration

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
    Migration(
        version=2,
        statements="""
        CREATE TABLE IF NOT EXISTS welcome_leave_config (
            guild_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS welcome_boost_config (
            guild_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            message TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        """,
    ),
    Migration(
        version=3,
        statements="""
        ALTER TABLE welcome_config
            ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
        ALTER TABLE welcome_leave_config
            ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
        ALTER TABLE welcome_boost_config
            ADD COLUMN card_template TEXT NOT NULL DEFAULT 'aurora';
        """,
    ),
]
