"""Thread/channel summary tool."""

from __future__ import annotations

import json
from typing import Any

import discord

from modules.ai_chat.memory import make_scope_key


async def thread_summary(
    processor: Any,
    guild: discord.Guild,
    channel: Any,
    limit: int = 30,
) -> str:
    if processor is None:
        return json.dumps({"error": "summary is unavailable"})
    limit = max(5, min(int(limit), 50))
    scope = (
        make_scope_key(thread_id=channel.id)
        if isinstance(channel, discord.Thread)
        else make_scope_key(channel_id=channel.id)
    )
    summary = await processor.summarize(scope, guild.id, limit)
    if summary is None:
        return json.dumps({"error": "No conversation to summarize."})
    return json.dumps({"summary": summary, "scope": scope}, ensure_ascii=False)
