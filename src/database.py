"""Small SQLite layer with per-module migrations.

Each module owns its tables and declares its own migrations, so modules stay
independent and can be loaded, unloaded or reloaded at runtime.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

logger = logging.getLogger(__name__)

_MIGRATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    module TEXT NOT NULL,
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    PRIMARY KEY (module, version)
)
"""


@dataclass(frozen=True, slots=True)
class Migration:
    """One ordered schema change belonging to a module."""

    version: int
    statements: str


def split_statements(script: str) -> list[str]:
    """Split a SQL script into statements without breaking triggers or comments."""
    statements: list[str] = []
    buffer = ""
    for char in script:
        buffer += char
        if char == ";" and sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement:
                statements.append(statement)
            buffer = ""
    remainder = buffer.strip()
    if remainder:
        statements.append(remainder)
    return statements


class Database:
    def __init__(self, path: Path | str = ":memory:") -> None:
        self._path = str(path)
        self._connection: aiosqlite.Connection | None = None

    @property
    def connection(self) -> aiosqlite.Connection:
        if self._connection is None:
            raise RuntimeError("Database is not connected")
        return self._connection

    async def connect(self) -> None:
        if self._connection is not None:
            return
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = await aiosqlite.connect(self._path)
        self._connection.row_factory = aiosqlite.Row
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._connection.execute("PRAGMA busy_timeout=5000")
        await self._connection.execute(_MIGRATIONS_TABLE)
        await self._connection.commit()
        logger.debug("SQLite connected at %s", self._path)

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
            logger.debug("SQLite connection closed")

    async def execute(self, sql: str, parameters: Sequence[Any] = ()) -> aiosqlite.Cursor:
        started = time.monotonic()
        cursor = await self.connection.execute(sql, parameters)
        await self.connection.commit()
        elapsed = time.monotonic() - started
        if elapsed > 0.1:
            logger.warning("Slow SQL write (%.0fms): %s", elapsed * 1000, sql[:200])
        return cursor

    async def executemany(self, sql: str, parameters: Sequence[Sequence[Any]]) -> aiosqlite.Cursor:
        started = time.monotonic()
        cursor = await self.connection.executemany(sql, parameters)
        await self.connection.commit()
        elapsed = time.monotonic() - started
        if elapsed > 0.1:
            logger.warning("Slow SQL batch (%.0fms): %s", elapsed * 1000, sql[:200])
        return cursor

    async def fetchone(self, sql: str, parameters: Sequence[Any] = ()) -> aiosqlite.Row | None:
        cursor = await self.connection.execute(sql, parameters)
        try:
            return await cursor.fetchone()
        finally:
            await cursor.close()

    async def fetchall(self, sql: str, parameters: Sequence[Any] = ()) -> list[aiosqlite.Row]:
        started = time.monotonic()
        cursor = await self.connection.execute(sql, parameters)
        try:
            rows = list(await cursor.fetchall())
        finally:
            await cursor.close()
        elapsed = time.monotonic() - started
        if elapsed > 0.1:
            logger.warning("Slow SQL read (%.0fms): %s", elapsed * 1000, sql[:200])
        return rows

    async def fetchval(self, sql: str, parameters: Sequence[Any] = ()) -> Any:
        row = await self.fetchone(sql, parameters)
        return row[0] if row is not None else None

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        connection = self.connection
        # sqlite3 only starts implicit transactions for DML, so DDL needs an explicit BEGIN.
        await connection.execute("BEGIN")
        try:
            yield connection
        except Exception:
            await connection.rollback()
            logger.warning("SQLite transaction rolled back", exc_info=True)
            raise
        else:
            await connection.commit()

    async def migrate(self, module: str, migrations: Sequence[Migration]) -> list[int]:
        """Apply pending migrations for ``module`` and return the versions applied."""
        applied = {
            row["version"]
            for row in await self.fetchall(
                "SELECT version FROM schema_migrations WHERE module = ?", (module,)
            )
        }
        pending = sorted(
            (migration for migration in migrations if migration.version not in applied),
            key=lambda migration: migration.version,
        )
        applied_now: list[int] = []
        for migration in pending:
            async with self.transaction() as connection:
                for statement in split_statements(migration.statements):
                    await connection.execute(statement)
                await connection.execute(
                    "INSERT INTO schema_migrations (module, version, applied_at) VALUES (?, ?, ?)",
                    (module, migration.version, datetime.now(UTC).isoformat()),
                )
            applied_now.append(migration.version)
            logger.info("Applied migration %s v%s", module, migration.version)
        return applied_now
