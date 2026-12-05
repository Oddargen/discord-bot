"""Command lifecycle logs must carry enough context to debug a failure."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import discord

from bot import DiscordBot


class FakeUser:
    id = 7

    def __str__(self) -> str:
        return "Tester#0001"


def make_interaction() -> SimpleNamespace:
    return SimpleNamespace(
        id=42,
        type=discord.InteractionType.application_command,
        command=SimpleNamespace(qualified_name="logs webhook set"),
        user=FakeUser(),
        guild=SimpleNamespace(id=99),
        channel=SimpleNamespace(id=123),
        data={"name": "webhook", "options": [{"name": "url", "value": "secret"}]},
    )


async def test_command_start_and_completion_are_logged(caplog) -> None:
    bot = DiscordBot.__new__(DiscordBot)
    bot._command_starts = {}
    interaction = make_interaction()

    with caplog.at_level(logging.INFO, logger="bot"):
        await bot.on_interaction(interaction)  # type: ignore[arg-type]
        await bot.on_app_command_completion(  # type: ignore[arg-type]
            interaction, interaction.command
        )

    assert "Command start /logs webhook set" in caplog.text
    assert "user=Tester#0001 (7) guild=99 channel=123" in caplog.text
    assert "Command ok /logs webhook set" in caplog.text
    assert "duration=" in caplog.text
    assert interaction.id not in bot._command_starts
