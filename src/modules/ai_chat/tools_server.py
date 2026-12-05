"""Read-only lookups for server data already stored by other modules."""

from __future__ import annotations

import json
from typing import Any

import discord

from modules.custom.repository import CustomRepository
from modules.stats.repository import StatsRepository
from modules.tags.repository import TagRepository
from modules.tickets.repository import TicketRepository


def _ticket(ticket: Any) -> dict[str, Any]:
    return {
        "id": ticket.id,
        "number": ticket.number,
        "status": ticket.status,
        "channel_id": ticket.channel_id,
        "user_id": ticket.user_id,
        "claimed_by": ticket.claimed_by,
        "created_at": ticket.created_at,
    }


async def server_stats(bot: Any, guild: discord.Guild, days: int = 30) -> str:
    days = max(1, min(int(days), 365))
    current = {
        "members": guild.member_count,
        "text_channels": len(guild.text_channels),
        "voice_channels": len(guild.voice_channels),
        "roles": len(guild.roles),
        "boosts": guild.premium_subscription_count,
    }
    try:
        repository = StatsRepository(bot.db)
        history = await repository.history(guild.id, days)
        latest = await repository.latest(guild.id)
    except Exception as exc:
        return json.dumps({"current": current, "warning": f"snapshot history unavailable: {exc}"})
    growth = None
    if len(history) >= 2:
        growth = history[-1].members - history[0].members
    return json.dumps(
        {
            "current": current,
            "latest_snapshot": {
                "captured_at": latest.captured_at,
                "members": latest.members,
                "text_channels": latest.text_channels,
                "voice_channels": latest.voice_channels,
                "roles": latest.roles,
                "boosts": latest.boosts,
            }
            if latest
            else None,
            "member_growth": growth,
            "window_days": days,
        },
        ensure_ascii=False,
    )


async def ticket_lookup(
    bot: Any,
    guild: discord.Guild,
    channel: Any,
    user: Any,
    action: str = "current",
) -> str:
    action = action.strip().lower()
    try:
        repository = TicketRepository(bot.db)
        if action == "stats":
            stats = await repository.stats(guild.id)
            return json.dumps(
                {
                    "total": stats.total,
                    "open": stats.open,
                    "closed": stats.closed,
                    "claimed": stats.claimed,
                    "claims": stats.claims,
                    "closes": stats.closes,
                },
                ensure_ascii=False,
            )
        if action == "user":
            ticket = await repository.get_open_for_user(guild.id, user.id)
            return json.dumps(
                {"ticket": _ticket(ticket) if ticket else None},
                ensure_ascii=False,
            )
        if action == "current":
            ticket = await repository.get_by_channel(channel.id)
            return json.dumps(
                {"ticket": _ticket(ticket) if ticket else None},
                ensure_ascii=False,
            )
    except Exception as exc:
        return json.dumps({"error": f"ticket lookup failed: {exc}"})
    return json.dumps({"error": f"Unknown action: {action}"})


async def member_info(guild: discord.Guild, query: str) -> str:
    query = query.strip()
    if not query:
        return json.dumps({"error": "empty query"})
    members: list[discord.Member] = []
    if query.isdigit():
        member = guild.get_member(int(query))
        if member is not None:
            members = [member]
        else:
            try:
                members = [await guild.fetch_member(int(query))]
            except Exception:
                members = []
    if not members:
        try:
            members = [member async for member in guild.query_members(query=query, limit=5)]
        except Exception:
            needle = query.casefold()
            members = [
                member
                for member in guild.members
                if needle in member.display_name.casefold() or needle in member.name.casefold()
            ][:5]
    if not members:
        return json.dumps({"query": query, "results": []})
    return json.dumps(
        {
            "query": query,
            "results": [
                {
                    "id": member.id,
                    "name": member.name,
                    "display_name": member.display_name,
                    "bot": member.bot,
                    "status": str(member.status),
                    "joined_at": member.joined_at.isoformat() if member.joined_at else None,
                    "created_at": member.created_at.isoformat(),
                    "roles": [role.name for role in member.roles if role.name != "@everyone"],
                }
                for member in members[:5]
            ],
        },
        ensure_ascii=False,
    )


async def tag_lookup(bot: Any, guild: discord.Guild, name: str = "", query: str = "") -> str:
    try:
        repository = TagRepository(bot.db)
        if name.strip():
            tag = await repository.get(guild.id, name.strip())
            if tag is None:
                return json.dumps({"error": f"No tag named {name.strip()}"})
            return json.dumps(
                {
                    "name": tag.name,
                    "content": tag.content,
                    "uses": tag.uses,
                    "created_at": tag.created_at.isoformat(),
                },
                ensure_ascii=False,
            )
        needle = query.strip().casefold()
        tags = await repository.list_tags(guild.id)
        return json.dumps(
            {
                "tags": [
                    {"name": tag.name, "content": tag.content[:500], "uses": tag.uses}
                    for tag in tags
                    if (
                        not needle
                        or needle in tag.name.casefold()
                        or needle in tag.content.casefold()
                    )
                ][:10]
            },
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps({"error": f"tag lookup failed: {exc}"})


async def custom_command_lookup(
    bot: Any, guild: discord.Guild, name: str = "", query: str = ""
) -> str:
    try:
        repository = CustomRepository(bot.db)
        if name.strip():
            command = await repository.get_command(guild.id, name.strip())
            if command is None:
                return json.dumps({"error": f"No custom command named {name.strip()}"})
            return json.dumps(
                {"name": command.name, "response": command.response},
                ensure_ascii=False,
            )
        needle = query.strip().casefold()
        commands = await repository.list_commands(guild.id)
        return json.dumps(
            {
                "commands": [
                    {"name": command.name, "response": command.response[:500]}
                    for command in commands
                    if not needle
                    or needle in command.name.casefold()
                    or needle in command.response.casefold()
                ][:10]
            },
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps({"error": f"custom command lookup failed: {exc}"})
