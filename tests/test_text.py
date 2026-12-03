"""Template rendering and truncation."""

from __future__ import annotations

from discord_bot.utils.text import render_template, truncate


def test_render_template_replaces_known_values() -> None:
    assert (
        render_template("Welcome {member} to {guild}!", member="Alice", guild="Test")
        == "Welcome Alice to Test!"
    )


def test_render_template_leaves_unknown_placeholders() -> None:
    assert render_template("Hello {unknown} {member}", member="Bob") == "Hello {unknown} Bob"


def test_render_template_ignores_stray_braces() -> None:
    assert render_template("JSON: { } {{ok}}", member="x") == "JSON: { } {{ok}}"


def test_truncate() -> None:
    assert truncate("hello", 10) == "hello"
    assert truncate("hello world", 8) == "hello w…"
    assert truncate("hello", 0) == ""
    assert truncate("hello", 1) == "…"
