"""Shared embed builders so every module looks consistent."""

from __future__ import annotations

import discord

COLOR_INFO = 0x48E70D
COLOR_SUCCESS = 0x57F287
COLOR_WARNING = 0xFEE75C
COLOR_ERROR = 0xED4245


def embed(
    *,
    title: str | None = None,
    description: str | None = None,
    color: int = COLOR_INFO,
    footer: str | None = None,
) -> discord.Embed:
    result = discord.Embed(title=title, description=description, color=color)
    if footer:
        result.set_footer(text=footer)
    return result


def success(title: str, description: str | None = None) -> discord.Embed:
    return embed(title=title, description=description, color=COLOR_SUCCESS)


def info(title: str, description: str | None = None) -> discord.Embed:
    return embed(title=title, description=description, color=COLOR_INFO)


def warning(title: str, description: str | None = None) -> discord.Embed:
    return embed(title=title, description=description, color=COLOR_WARNING)


def error(title: str, description: str | None = None) -> discord.Embed:
    return embed(title=title, description=description, color=COLOR_ERROR)
