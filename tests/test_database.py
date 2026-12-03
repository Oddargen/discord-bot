"""Database wrapper and per-module migrations."""

from __future__ import annotations

import sqlite3

import pytest

from discord_bot.database import Database, Migration, split_statements


async def test_execute_and_fetch(database: Database) -> None:
    await database.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    await database.execute("INSERT INTO items (name) VALUES (?)", ("one",))
    await database.executemany("INSERT INTO items (name) VALUES (?)", [("two",), ("three",)])

    assert await database.fetchval("SELECT COUNT(*) FROM items") == 3
    row = await database.fetchone("SELECT name FROM items WHERE id = 1")
    assert row is not None and row["name"] == "one"
    assert [row["name"] for row in await database.fetchall("SELECT name FROM items")] == [
        "one",
        "two",
        "three",
    ]


async def test_migrations_are_applied_once(database: Database) -> None:
    migrations = [Migration(1, "CREATE TABLE demo (id INTEGER);")]
    assert await database.migrate("demo", migrations) == [1]
    assert await database.migrate("demo", migrations) == []
    assert await database.fetchval("SELECT COUNT(*) FROM schema_migrations") == 1


async def test_migrations_are_ordered(database: Database) -> None:
    migrations = [
        Migration(2, "ALTER TABLE demo ADD COLUMN label TEXT;"),
        Migration(1, "CREATE TABLE demo (id INTEGER);"),
    ]
    assert await database.migrate("demo", migrations) == [1, 2]
    columns = await database.fetchall("PRAGMA table_info(demo)")
    assert {column["name"] for column in columns} == {"id", "label"}


async def test_migration_with_several_statements(database: Database) -> None:
    migrations = [Migration(1, "CREATE TABLE a (id INTEGER); CREATE TABLE b (id INTEGER);")]
    assert await database.migrate("multi", migrations) == [1]
    rows = await database.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert {"a", "b"} <= {row["name"] for row in rows}


async def test_failed_migration_is_rolled_back(database: Database) -> None:
    migrations = [Migration(1, "CREATE TABLE a (id INTEGER); CREATE TABLE b (;")]
    with pytest.raises(sqlite3.OperationalError):
        await database.migrate("broken", migrations)
    rows = await database.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert "a" not in {row["name"] for row in rows}
    assert await database.fetchval("SELECT COUNT(*) FROM schema_migrations") == 0


def test_split_statements_keeps_trigger_bodies() -> None:
    script = """
    CREATE TABLE t (id INTEGER);
    CREATE TRIGGER tr AFTER INSERT ON t BEGIN
        UPDATE t SET id = id + 1;
    END;
    """
    statements = split_statements(script)
    assert len(statements) == 2
    assert statements[0].startswith("CREATE TABLE")
    assert "END;" in statements[1]


async def test_transaction_rolls_back(database: Database) -> None:
    await database.execute("CREATE TABLE items (id INTEGER PRIMARY KEY)")

    with pytest.raises(RuntimeError):
        async with database.transaction() as connection:
            await connection.execute("INSERT INTO items (id) VALUES (1)")
            raise RuntimeError("boom")

    assert await database.fetchval("SELECT COUNT(*) FROM items") == 0


async def test_connect_is_idempotent() -> None:
    database = Database(":memory:")
    await database.connect()
    await database.connect()
    await database.close()
    await database.close()
