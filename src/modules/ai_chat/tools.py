"""Tool registry for the AI chat module."""

from __future__ import annotations

import json
from typing import Any

from modules.ai_chat.render import render_visual
from modules.ai_chat.tools_discord import discord_search
from modules.ai_chat.tools_github import github_lookup
from modules.ai_chat.tools_math import safe_eval_math
from modules.ai_chat.tools_reminder import reminder
from modules.ai_chat.tools_server import (
    custom_command_lookup,
    member_info,
    server_stats,
    tag_lookup,
    ticket_lookup,
)
from modules.ai_chat.tools_thread import thread_summary, translate
from modules.ai_chat.tools_time import time_now
from modules.ai_chat.tools_url import read_url
from modules.ai_chat.tools_weather import weather
from modules.ai_chat.tools_web import web_search
from modules.ai_chat.tools_wikipedia import wikipedia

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


TOOL_DEFINITIONS.extend(
    [
        {
            "type": "function",
            "function": {
                "name": "time_now",
                "description": "Get the current date and time in an IANA timezone.",
                "parameters": {
                    "type": "object",
                    "properties": {"timezone": {"type": "string"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "weather",
                "description": "Get current weather and a short forecast for a place.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "location": {"type": "string"},
                        "days": {"type": "integer", "minimum": 1, "maximum": 5},
                    },
                    "required": ["location"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "wikipedia",
                "description": "Look up a topic on Wikipedia and return a summary or results.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "language": {"type": "string"},
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_url",
                "description": "Read the text of a public http or https web page.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "max_chars": {"type": "integer", "minimum": 200, "maximum": 8000},
                    },
                    "required": ["url"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "reminder",
                "description": "Create, list or cancel a personal reminder in this channel.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["create", "list", "cancel"],
                        },
                        "text": {"type": "string"},
                        "when": {"type": "string"},
                        "reminder_id": {"type": "integer"},
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "server_stats",
                "description": "Read current server counts and recent member growth.",
                "parameters": {
                    "type": "object",
                    "properties": {"days": {"type": "integer", "minimum": 1, "maximum": 365}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "ticket_lookup",
                "description": "Read this channel's ticket, your open ticket or ticket statistics.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["current", "user", "stats"],
                        }
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "github_lookup",
                "description": "Read a GitHub repo, issue, pull request, file or search repos.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {
                            "type": "string",
                            "enum": ["repo", "issue", "pr", "search", "file"],
                        },
                        "repo": {"type": "string"},
                        "number": {"type": "integer"},
                        "query": {"type": "string"},
                    },
                    "required": ["action"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "member_info",
                "description": "Look up server members by id or name.",
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "tag_lookup",
                "description": "Read a server tag by name or search available tags.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "query": {"type": "string"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "custom_command_lookup",
                "description": "Read a custom server command or list custom commands.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "query": {"type": "string"},
                    },
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "thread_summary",
                "description": "Summarize this channel or thread conversation.",
                "parameters": {
                    "type": "object",
                    "properties": {"limit": {"type": "integer", "minimum": 5, "maximum": 50}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "translate",
                "description": "Translate text into a target language.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "target": {"type": "string"},
                        "source": {"type": "string"},
                    },
                    "required": ["text", "target"],
                },
            },
        },
    ]
)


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
    bot: Any | None = None,
    user: Any | None = None,
    processor: Any | None = None,
    client: Any | None = None,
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
        if name == "time_now":
            return await time_now(str(arguments.get("timezone") or "Europe/Paris"))
        if name == "weather":
            return await weather(
                str(arguments.get("location") or ""),
                int(arguments.get("days") or 3),
            )
        if name == "wikipedia":
            return await wikipedia(
                str(arguments.get("query") or ""),
                str(arguments.get("language") or "fr"),
            )
        if name == "read_url":
            return await read_url(
                str(arguments.get("url") or ""),
                int(arguments.get("max_chars") or 4000),
            )
        if name == "reminder":
            if processor is None or user is None:
                return json.dumps({"error": "reminder context is unavailable"})
            return await reminder(
                str(arguments.get("action") or ""),
                memory=processor.memory,
                guild=guild,
                channel=channel,
                user=user,
                text=str(arguments.get("text") or ""),
                when=str(arguments.get("when") or ""),
                reminder_id=arguments.get("reminder_id"),
            )
        if name == "server_stats":
            if bot is None:
                return json.dumps({"error": "server stats are unavailable"})
            return await server_stats(bot, guild, int(arguments.get("days") or 30))
        if name == "ticket_lookup":
            if bot is None or user is None:
                return json.dumps({"error": "ticket lookup is unavailable"})
            return await ticket_lookup(
                bot,
                guild,
                channel,
                user,
                str(arguments.get("action") or "current"),
            )
        if name == "github_lookup":
            return await github_lookup(
                str(arguments.get("action") or ""),
                str(arguments.get("repo") or ""),
                arguments.get("number"),
                str(arguments.get("query") or ""),
                token=settings.github_token_value if settings else None,
            )
        if name == "member_info":
            return await member_info(guild, str(arguments.get("query") or ""))
        if name == "tag_lookup":
            if bot is None:
                return json.dumps({"error": "tag lookup is unavailable"})
            return await tag_lookup(
                bot,
                guild,
                str(arguments.get("name") or ""),
                str(arguments.get("query") or ""),
            )
        if name == "custom_command_lookup":
            if bot is None:
                return json.dumps({"error": "custom command lookup is unavailable"})
            return await custom_command_lookup(
                bot,
                guild,
                str(arguments.get("name") or ""),
                str(arguments.get("query") or ""),
            )
        if name == "thread_summary":
            return await thread_summary(
                processor,
                guild,
                channel,
                int(arguments.get("limit") or 30),
            )
        if name == "translate":
            return await translate(
                client,
                str(arguments.get("text") or ""),
                str(arguments.get("target") or "français"),
                str(arguments.get("source") or "auto"),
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
