"""The /config panel builds and renders without a live Discord connection."""

from __future__ import annotations

from typing import Any

from guild_settings import GuildSettings
from modules.config.views import ConfigView


class FakeCog:
    def __init__(self, settings: GuildSettings) -> None:
        self.settings = settings


class FakeGuild:
    id = 1
    name = "Test"

    def get_channel(self, channel_id: int) -> Any | None:
        return None

    def get_role(self, role_id: int) -> Any | None:
        return None


async def test_view_builds_and_renders(database) -> None:
    settings = GuildSettings(database)
    await settings.ensure_schema()
    await settings.set(1, "log_channel_id", 42)
    view = ConfigView(FakeCog(settings), FakeGuild())  # type: ignore[arg-type]
    assert view.section == "logs"
    assert len(view.children) == 3
    embed = await view.render()
    assert embed.title == "Configuration"
    assert any(field.name and "Logs" in field.name for field in embed.fields)

    view.section = "tickets"
    view._build()
    assert len(view.children) == 4

    view.section = "github"
    view._build()
    assert len(view.children) == 3

    view.section = "stats"
    view._build()
    assert len(view.children) == 3
