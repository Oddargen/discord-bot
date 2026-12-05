"""Custom command and autoresponder persistence and matching."""

from __future__ import annotations

from modules.custom.migrations import MIGRATIONS
from modules.custom.repository import CustomRepository, matches


async def test_custom_commands(database) -> None:
    await database.migrate("custom", MIGRATIONS)
    repo = CustomRepository(database)

    assert await repo.add_command(1, "rules", "Read the rules", 42) is True
    assert await repo.add_command(1, "rules", "Duplicate", 42) is False
    command = await repo.get_command(1, "rules")
    assert command is not None
    assert command.response == "Read the rules"
    assert [item.name for item in await repo.list_commands(1)] == ["rules"]
    assert await repo.remove_command(1, "rules") is True
    assert await repo.remove_command(1, "rules") is False


async def test_autoresponders(database) -> None:
    await database.migrate("custom", MIGRATIONS)
    repo = CustomRepository(database)

    rule_id = await repo.add_autoresponder(1, "hello", "contains", "Hi there", 42)
    rules = await repo.list_autoresponders(1)
    assert len(rules) == 1
    assert rules[0].id == rule_id
    assert rules[0].match_type == "contains"
    assert await repo.remove_autoresponder(1, rule_id) is True
    assert await repo.remove_autoresponder(1, rule_id) is False


def test_matching() -> None:
    assert matches("exact", "hello", "Hello") is True
    assert matches("exact", "hello", "hello there") is False
    assert matches("contains", "hello", "well hello there") is True
    assert matches("startswith", "hello", "hello there") is True
    assert matches("startswith", "hello", "well hello") is False
    assert matches("contains", "", "hello") is False
