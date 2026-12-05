"""Tool registry for the AI chat module."""

from __future__ import annotations

import json
from typing import Any

from modules.ai_chat.render import render_visual
from modules.ai_chat.tools_discord import discord_search
from modules.ai_chat.tools_math import safe_eval_math
from modules.ai_chat.tools_web import web_search

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "safe_eval_math",
            "description": "Evaluate a safe arithmetic or trigonometry expression.",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string"},
                    "precision": {"type": "integer", "minimum": 1, "maximum": 16},
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "discord_search",
            "description": (
                "Search members, channels, roles, threads or recent channel history in this server."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["members", "channels", "roles", "threads", "history"],
                    },
                    "query": {"type": "string"},
                    "channel_id": {"type": "integer"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 25},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web for current facts and news.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render_visual",
            "description": "Render a line, bar, pie or table image from structured data.",
            "parameters": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": ["line", "bar", "pie", "table"]},
                    "title": {"type": "string"},
                    "data": {"type": "object"},
                    "options": {"type": "object"},
                },
                "required": ["type", "title", "data"],
            },
        },
    },
]


def enabled_tool_definitions(settings: Any) -> list[dict[str, Any]]:
    if settings.tavily_key_value or settings.brave_search_key_value:
        return list(TOOL_DEFINITIONS)
    return [tool for tool in TOOL_DEFINITIONS if tool["function"]["name"] != "web_search"]


def parse_arguments(arguments: str | dict | None) -> dict:
    if isinstance(arguments, dict):
        return arguments
    if not arguments:
        return {}
    try:
        loaded = json.loads(arguments)
    except (TypeError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


async def execute_tool(
    name: str,
    arguments: dict,
    *,
    guild: Any,
    channel: Any,
    settings: Any | None = None,
) -> str:
    try:
        if name == "safe_eval_math":
            return safe_eval_math(
                str(arguments.get("expression") or ""),
                int(arguments.get("precision") or 10),
            )
        if name == "discord_search":
            return await discord_search(
                guild,
                channel,
                str(arguments.get("action") or ""),
                query=arguments.get("query"),
                channel_id=arguments.get("channel_id"),
                limit=int(arguments.get("limit") or 10),
            )
        if name == "render_visual":
            return await render_visual(
                str(arguments.get("type") or ""),
                str(arguments.get("title") or "Chart"),
                arguments.get("data") or {},
                arguments.get("options") or {},
            )
        if name == "web_search":
            return await web_search(
                str(arguments.get("query") or ""),
                int(arguments.get("limit") or 5),
                tavily_key=settings.tavily_key_value if settings else None,
                brave_key=settings.brave_search_key_value if settings else None,
            )
    except Exception as exc:
        return f"Error: {exc}"
    return f"Unknown tool: {name}"


def attachments_from_results(results: list[str]) -> list[str]:
    paths: list[str] = []
    for result in results:
        try:
            payload = json.loads(result)
        except (TypeError, json.JSONDecodeError):
            continue
        path = payload.get("image_path") if isinstance(payload, dict) else None
        if isinstance(path, str) and path not in paths:
            paths.append(path)
    return paths[:3]
