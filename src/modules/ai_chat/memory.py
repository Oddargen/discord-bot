"""SQLite persistence and retrieval for AI chat."""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import dataclass

from database import Database

CHANNEL_MODES = ("normal", "thread")
MAX_RESULTS = 50


@dataclass(frozen=True, slots=True)
class Turn:
    turn_id: str
    guild_id: int
    channel_id: int
    thread_id: int | None
    scope_key: str
    user_id: int
    user_name: str
    user_content: str
    assistant_content: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Fact:
    id: int
    fact: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Knowledge:
    id: int
    source: str
    title: str
    content: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Reminder:
    id: int
    guild_id: int
    channel_id: int
    user_id: int
    text: str
    due_at: str
    created_at: str


def make_scope_key(*, channel_id: int | None = None, thread_id: int | None = None) -> str:
    if thread_id is not None:
        return f"thread:{thread_id}"
    return f"channel:{channel_id}"


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=False))
    norm_left = math.sqrt(sum(value * value for value in left))
    norm_right = math.sqrt(sum(value * value for value in right))
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)


class MemoryStore:
    def __init__(self, database: Database) -> None:
        self.db = database

    async def set_channel_mode(self, guild_id: int, channel_id: int, mode: str) -> None:
        if mode not in CHANNEL_MODES:
            raise ValueError(f"Unknown channel mode: {mode}")
        await self.db.execute(
            """
            INSERT INTO ai_chat_channels (guild_id, channel_id, mode)
            VALUES (?, ?, ?)
            ON CONFLICT(guild_id, channel_id) DO UPDATE SET mode = excluded.mode
            """,
            (guild_id, channel_id, mode),
        )

    async def get_channel_mode(self, guild_id: int, channel_id: int | None) -> str | None:
        if channel_id is None:
            return None
        value = await self.db.fetchval(
            "SELECT mode FROM ai_chat_channels WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        )
        return str(value) if value is not None else None

    async def list_channels(self, guild_id: int) -> dict[int, str]:
        rows = await self.db.fetchall(
            "SELECT channel_id, mode FROM ai_chat_channels WHERE guild_id = ? ORDER BY channel_id",
            (guild_id,),
        )
        return {int(row["channel_id"]): str(row["mode"]) for row in rows}

    async def remove_channel(self, guild_id: int, channel_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_channels WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        )
        return cursor.rowcount > 0

    async def add_turn(
        self,
        *,
        guild_id: int,
        channel_id: int,
        thread_id: int | None,
        scope_key: str,
        user_id: int,
        user_name: str,
        user_content: str,
        assistant_content: str,
    ) -> str:
        turn_id = uuid.uuid4().hex
        await self.db.execute(
            """
            INSERT INTO ai_chat_turns
                (turn_id, guild_id, channel_id, thread_id, scope_key,
                 user_id, user_name, user_content, assistant_content)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                turn_id,
                guild_id,
                channel_id,
                thread_id,
                scope_key,
                user_id,
                user_name,
                user_content,
                assistant_content,
            ),
        )
        return turn_id

    async def recent_turns(self, scope_key: str, limit: int = 15) -> list[Turn]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT turn_id, guild_id, channel_id, thread_id, scope_key,
                   user_id, user_name, user_content, assistant_content, created_at
            FROM ai_chat_turns
            WHERE scope_key = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (scope_key, limit),
        )
        return [turn for row in reversed(rows) if (turn := self._turn(row)) is not None]

    async def count_turns(self, scope_key: str) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM ai_chat_turns WHERE scope_key = ?", (scope_key,)
        )
        return int(value or 0)

    async def clear_scope(self, scope_key: str) -> int:
        count = await self.count_turns(scope_key)
        await self.db.execute(
            """
            DELETE FROM ai_chat_embeddings
            WHERE turn_id IN (SELECT turn_id FROM ai_chat_turns WHERE scope_key = ?)
            """,
            (scope_key,),
        )
        await self.db.execute("DELETE FROM ai_chat_turns WHERE scope_key = ?", (scope_key,))
        await self.db.execute("DELETE FROM ai_chat_summaries WHERE scope_key = ?", (scope_key,))
        return count

    async def forget_turn(
        self, turn_id: str, *, guild_id: int | None = None, scope_key: str | None = None
    ) -> bool:
        where = "turn_id = ?"
        params: list[object] = [turn_id]
        if guild_id is not None:
            where += " AND guild_id = ?"
            params.append(guild_id)
        if scope_key is not None:
            where += " AND scope_key = ?"
            params.append(scope_key)
        row = await self.db.fetchone(f"SELECT turn_id FROM ai_chat_turns WHERE {where}", params)
        if row is None:
            return False
        await self.db.execute("DELETE FROM ai_chat_embeddings WHERE turn_id = ?", (turn_id,))
        cursor = await self.db.execute("DELETE FROM ai_chat_turns WHERE turn_id = ?", (turn_id,))
        return cursor.rowcount > 0

    async def add_fact(
        self,
        guild_id: int,
        user_id: int,
        fact: str,
        source_turn_id: str | None = None,
    ) -> bool:
        fact = fact.strip()
        if not fact:
            return False
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO ai_chat_facts
                (guild_id, user_id, fact, source_turn_id)
            VALUES (?, ?, ?, ?)
            """,
            (guild_id, user_id, fact, source_turn_id),
        )
        return cursor.rowcount > 0

    async def facts(self, guild_id: int, user_id: int, limit: int = 10) -> list[str]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT fact FROM ai_chat_facts
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [str(row["fact"]) for row in reversed(rows)]

    async def list_facts(self, guild_id: int, user_id: int, limit: int = 50) -> list[Fact]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT id, fact, created_at FROM ai_chat_facts
            WHERE guild_id = ? AND user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [
            Fact(id=int(row["id"]), fact=str(row["fact"]), created_at=str(row["created_at"]))
            for row in rows
        ]

    async def delete_fact(self, guild_id: int, user_id: int, fact_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_facts WHERE id = ? AND guild_id = ? AND user_id = ?",
            (fact_id, guild_id, user_id),
        )
        return cursor.rowcount > 0

    async def clear_facts(self, guild_id: int, user_id: int) -> int:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_facts WHERE guild_id = ? AND user_id = ?",
            (guild_id, user_id),
        )
        return cursor.rowcount

    async def add_summary(self, guild_id: int, scope_key: str, summary: str) -> None:
        summary = summary.strip()
        if not summary:
            return
        await self.db.execute(
            "INSERT INTO ai_chat_summaries (guild_id, scope_key, summary) VALUES (?, ?, ?)",
            (guild_id, scope_key, summary),
        )

    async def latest_summary(self, guild_id: int, scope_key: str) -> str | None:
        value = await self.db.fetchval(
            """
            SELECT summary FROM ai_chat_summaries
            WHERE guild_id = ? AND scope_key = ?
            ORDER BY id DESC LIMIT 1
            """,
            (guild_id, scope_key),
        )
        return str(value) if value is not None else None

    async def clear_summaries(self, scope_key: str) -> int:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_summaries WHERE scope_key = ?", (scope_key,)
        )
        return cursor.rowcount

    async def add_knowledge(
        self,
        guild_id: int,
        source: str,
        title: str,
        content: str,
        embedding: list[float] | None = None,
    ) -> bool:
        content = content.strip()
        if not content:
            return False
        cursor = await self.db.execute(
            """
            INSERT OR IGNORE INTO ai_chat_knowledge
                (guild_id, source, title, content, embedding)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                source.strip() or "manual",
                title.strip() or "Server knowledge",
                content,
                json.dumps(embedding) if embedding else None,
            ),
        )
        return cursor.rowcount > 0

    async def list_knowledge(self, guild_id: int, limit: int = 50) -> list[Knowledge]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT id, source, title, content, created_at
            FROM ai_chat_knowledge
            WHERE guild_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (guild_id, limit),
        )
        return [self._knowledge(row) for row in rows]

    async def count_knowledge(self, guild_id: int) -> int:
        value = await self.db.fetchval(
            "SELECT COUNT(*) FROM ai_chat_knowledge WHERE guild_id = ?", (guild_id,)
        )
        return int(value or 0)

    async def delete_knowledge(self, guild_id: int, knowledge_id: int) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_knowledge WHERE id = ? AND guild_id = ?",
            (knowledge_id, guild_id),
        )
        return cursor.rowcount > 0

    async def clear_knowledge(self, guild_id: int) -> int:
        cursor = await self.db.execute(
            "DELETE FROM ai_chat_knowledge WHERE guild_id = ?", (guild_id,)
        )
        return cursor.rowcount

    async def search_knowledge(
        self,
        guild_id: int,
        query: str,
        vector: list[float] | None = None,
        limit: int = 5,
    ) -> list[Knowledge]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT id, source, title, content, embedding, created_at
            FROM ai_chat_knowledge
            WHERE guild_id = ?
            """,
            (guild_id,),
        )
        if vector:
            scored: list[tuple[float, Knowledge]] = []
            for row in rows:
                raw = row["embedding"]
                if not raw:
                    continue
                try:
                    stored = json.loads(str(raw))
                    score = cosine(vector, [float(value) for value in stored])
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                scored.append((score, self._knowledge(row)))
            if scored:
                scored.sort(key=lambda item: item[0], reverse=True)
                return [entry for _, entry in scored[:limit]]
        needle = query.strip().casefold()
        matches = [
            self._knowledge(row)
            for row in rows
            if not needle or needle in str(row["content"]).casefold()
        ]
        return matches[:limit]

    async def add_embedding(self, turn_id: str, model: str, vector: list[float]) -> None:
        await self.db.execute(
            """
            INSERT INTO ai_chat_embeddings (turn_id, model, vector)
            VALUES (?, ?, ?)
            ON CONFLICT(turn_id) DO UPDATE SET
                model = excluded.model,
                vector = excluded.vector
            """,
            (turn_id, model, json.dumps(vector)),
        )

    async def semantic_turns(
        self, scope_key: str, vector: list[float], limit: int = 5
    ) -> list[Turn]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT t.turn_id, t.guild_id, t.channel_id, t.thread_id, t.scope_key,
                   t.user_id, t.user_name, t.user_content, t.assistant_content,
                   t.created_at, e.vector
            FROM ai_chat_turns t
            JOIN ai_chat_embeddings e ON e.turn_id = t.turn_id
            WHERE t.scope_key = ?
            """,
            (scope_key,),
        )
        scored: list[tuple[float, Turn]] = []
        for row in rows:
            turn = self._turn(row)
            if turn is None:
                continue
            try:
                stored = json.loads(str(row["vector"]))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if not isinstance(stored, list):
                continue
            score = cosine(vector, [float(value) for value in stored])
            scored.append((score, turn))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [turn for _, turn in scored[:limit]]

    async def keyword_turns(self, scope_key: str, query: str, limit: int = 5) -> list[Turn]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        needle = f"%{query.strip()}%"
        rows = await self.db.fetchall(
            """
            SELECT turn_id, guild_id, channel_id, thread_id, scope_key,
                   user_id, user_name, user_content, assistant_content, created_at
            FROM ai_chat_turns
            WHERE scope_key = ? AND (user_content LIKE ? OR assistant_content LIKE ?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (scope_key, needle, needle, limit),
        )
        return [turn for row in reversed(rows) if (turn := self._turn(row)) is not None]

    async def add_reminder(
        self,
        guild_id: int,
        channel_id: int,
        user_id: int,
        text: str,
        due_at: str,
    ) -> int:
        value = await self.db.fetchval(
            """
            INSERT INTO ai_chat_reminders
                (guild_id, channel_id, user_id, text, due_at)
            VALUES (?, ?, ?, ?, ?)
            RETURNING id
            """,
            (guild_id, channel_id, user_id, text.strip(), due_at),
        )
        return int(value)

    async def list_reminders(self, guild_id: int, user_id: int, limit: int = 20) -> list[Reminder]:
        limit = max(1, min(int(limit), MAX_RESULTS))
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, channel_id, user_id, text, due_at, created_at
            FROM ai_chat_reminders
            WHERE guild_id = ? AND user_id = ? AND delivered = 0
            ORDER BY due_at, id
            LIMIT ?
            """,
            (guild_id, user_id, limit),
        )
        return [self._reminder(row) for row in rows]

    async def cancel_reminder(self, guild_id: int, user_id: int, reminder_id: int) -> bool:
        cursor = await self.db.execute(
            """
            DELETE FROM ai_chat_reminders
            WHERE id = ? AND guild_id = ? AND user_id = ? AND delivered = 0
            """,
            (reminder_id, guild_id, user_id),
        )
        return cursor.rowcount > 0

    async def due_reminders(self, now: str, limit: int = 50) -> list[Reminder]:
        rows = await self.db.fetchall(
            """
            SELECT id, guild_id, channel_id, user_id, text, due_at, created_at
            FROM ai_chat_reminders
            WHERE delivered = 0 AND due_at <= ?
            ORDER BY due_at, id
            LIMIT ?
            """,
            (now, max(1, min(int(limit), MAX_RESULTS))),
        )
        return [self._reminder(row) for row in rows]

    async def mark_reminder_delivered(self, reminder_id: int) -> None:
        await self.db.execute(
            "UPDATE ai_chat_reminders SET delivered = 1 WHERE id = ?",
            (reminder_id,),
        )

    @staticmethod
    def _reminder(row: object) -> Reminder:
        data = dict(row)  # type: ignore[arg-type]
        return Reminder(
            id=int(data["id"]),
            guild_id=int(data["guild_id"]),
            channel_id=int(data["channel_id"]),
            user_id=int(data["user_id"]),
            text=str(data["text"]),
            due_at=str(data["due_at"]),
            created_at=str(data["created_at"]),
        )

    @staticmethod
    def _knowledge(row: object) -> Knowledge:
        data = dict(row)  # type: ignore[arg-type]
        return Knowledge(
            id=int(data["id"]),
            source=str(data["source"]),
            title=str(data["title"]),
            content=str(data["content"]),
            created_at=str(data["created_at"]),
        )

    @staticmethod
    def _turn(row: object) -> Turn | None:
        if row is None:
            return None
        data = dict(row)  # type: ignore[arg-type]
        return Turn(
            turn_id=str(data["turn_id"]),
            guild_id=int(data["guild_id"]),
            channel_id=int(data["channel_id"]),
            thread_id=int(data["thread_id"]) if data["thread_id"] is not None else None,
            scope_key=str(data["scope_key"]),
            user_id=int(data["user_id"]),
            user_name=str(data["user_name"]),
            user_content=str(data["user_content"]),
            assistant_content=str(data["assistant_content"]),
            created_at=str(data["created_at"]),
        )
