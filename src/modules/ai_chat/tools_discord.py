"""Guild-scoped Discord search tool for the AI chat module."""

from __future__ import annotations

import json
from typing import Any


def _matches(value: str, query: str | None) -> bool:
    return not query or query.casefold() in value.casefold()


def _member(member: Any) -> dict[str, Any]:
    return {
        "id": str(getattr(member, "id", "")),
        "name": str(getattr(member, "display_name", getattr(member, "name", ""))),
        "bot": bool(getattr(member, "bot", False)),
        "roles": [str(getattr(role, "name", role)) for role in getattr(member, "roles", [])][:10],
    }


def _channel(channel: Any) -> dict[str, Any]:
    return {
        "id": str(getattr(channel, "id", "")),
        "name": str(getattr(channel, "name", "")),
        "type": str(getattr(getattr(channel, "type", None), "name", getattr(channel, "type", ""))),
        "category": str(getattr(getattr(channel, "category", None), "name", "")),
    }


def _role(role: Any) -> dict[str, Any]:
    return {
        "id": str(getattr(role, "id", "")),
        "name": str(getattr(role, "name", "")),
        "members": len(getattr(role, "members", ()) or ()),
    }


def _message(message: Any) -> dict[str, Any]:
    return {
        "id": str(getattr(message, "id", "")),
        "author": str(getattr(getattr(message, "author", None), "display_name", "")),
        "content": str(getattr(message, "content", ""))[:500],
        "created_at": str(getattr(message, "created_at", "")),
    }


async def _search_members(guild: Any, query: str | None, limit: int) -> list[dict[str, Any]]:
    members = list(getattr(guild, "members", ()) or ())
    if query and hasattr(guild, "query_members"):
        try:
            queried = [member async for member in guild.query_members(query=query, limit=limit)]
            members = queried or members
        except Exception:
            pass
    return [
        _member(member)
        for member in members
        if _matches(str(getattr(member, "display_name", getattr(member, "name", ""))), query)
        or _matches(str(getattr(member, "id", "")), query)
    ][:limit]


async def discord_search(
    guild: Any,
    channel: Any,
    action: str,
    query: str | None = None,
    channel_id: int | None = None,
    limit: int = 10,
) -> str:
    action = (action or "").strip().lower()
    limit = max(1, min(int(limit or 10), 25))
    try:
        if action == "members":
            results = await _search_members(guild, query, limit)
        elif action == "channels":
            results = [
                _channel(item)
                for item in getattr(guild, "channels", ())
                if _matches(str(getattr(item, "name", "")), query)
            ][:limit]
        elif action == "roles":
            results = [
                _role(item)
                for item in getattr(guild, "roles", ())
                if _matches(str(getattr(item, "name", "")), query)
            ][:limit]
        elif action == "threads":
            results = [
                _channel(item)
                for item in getattr(guild, "threads", ())
                if _matches(str(getattr(item, "name", "")), query)
            ][:limit]
        elif action == "history":
            target = guild.get_channel(int(channel_id)) if channel_id is not None else channel
            if target is None or not hasattr(target, "history"):
                return json.dumps({"error": "channel not found"})
            results = []
            async for message in target.history(limit=limit):
                if not query or _matches(str(getattr(message, "content", "")), query):
                    results.append(_message(message))
        else:
            return json.dumps({"error": f"unknown action: {action}"})
    except Exception as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps({"action": action, "results": results}, ensure_ascii=False)
