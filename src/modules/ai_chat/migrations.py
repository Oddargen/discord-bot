"""Database schema owned by the AI chat module."""

from __future__ import annotations

from database import Migration

MIGRATIONS = [
    Migration(
        version=1,
        statements="""
        CREATE TABLE IF NOT EXISTS ai_chat_channels (
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('normal', 'thread')),
            PRIMARY KEY (guild_id, channel_id)
        );

        CREATE TABLE IF NOT EXISTS ai_chat_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            turn_id TEXT NOT NULL UNIQUE,
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            thread_id INTEGER,
            scope_key TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            user_name TEXT NOT NULL,
            user_content TEXT NOT NULL,
            assistant_content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_ai_chat_turns_scope
            ON ai_chat_turns (guild_id, scope_key, id);

        CREATE TABLE IF NOT EXISTS ai_chat_facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            fact TEXT NOT NULL,
            source_turn_id TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (guild_id, user_id, fact)
        );
        CREATE INDEX IF NOT EXISTS idx_ai_chat_facts_user
            ON ai_chat_facts (guild_id, user_id, id);

        CREATE TABLE IF NOT EXISTS ai_chat_embeddings (
            turn_id TEXT PRIMARY KEY,
            model TEXT NOT NULL,
            vector TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (turn_id) REFERENCES ai_chat_turns (turn_id) ON DELETE CASCADE
        );
        """,
    ),
    Migration(
        version=2,
        statements="""
        CREATE TABLE IF NOT EXISTS ai_chat_summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            scope_key TEXT NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_ai_chat_summaries_scope
            ON ai_chat_summaries (guild_id, scope_key, id);

        CREATE TABLE IF NOT EXISTS ai_chat_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            source TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            embedding TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (guild_id, source, content)
        );
        CREATE INDEX IF NOT EXISTS idx_ai_chat_knowledge_guild
            ON ai_chat_knowledge (guild_id, id);
        """,
    ),
    Migration(
        version=3,
        statements="""
        CREATE TABLE IF NOT EXISTS ai_chat_reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            due_at TEXT NOT NULL,
            delivered INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_ai_chat_reminders_due
            ON ai_chat_reminders (delivered, due_at);
        """,
    ),
]
