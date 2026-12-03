"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from config import Settings
from database import Database


@pytest.fixture
def settings() -> Settings:
    return Settings(
        DISCORD_TOKEN="test-token",
        SYNC_COMMANDS=False,
        MONITOR_ENABLED="false",
        DATABASE_PATH=":memory:",
    )


@pytest.fixture
async def database() -> AsyncIterator[Database]:
    db = Database(":memory:")
    await db.connect()
    try:
        yield db
    finally:
        await db.close()
