"""Detect the privileged intents enabled for the Discord application.

Discord exposes them as application flags, so the bot can request exactly the
intents the developer portal allows instead of failing at login.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp
import discord

logger = logging.getLogger(__name__)

APPLICATION_URL = "https://discord.com/api/v10/applications/@me"
REQUEST_TIMEOUT = 10.0

GUILD_MEMBERS_FLAGS = (1 << 14) | (1 << 15)
MESSAGE_CONTENT_FLAGS = (1 << 18) | (1 << 19)


@dataclass(frozen=True, slots=True)
class IntentStatus:
    """Privileged intents the application is allowed to use."""

    members: bool
    message_content: bool


def parse_intent_flags(flags: int) -> IntentStatus:
    """Map ``GET /applications/@me`` flags to the two privileged intents."""
    return IntentStatus(
        members=bool(flags & GUILD_MEMBERS_FLAGS),
        message_content=bool(flags & MESSAGE_CONTENT_FLAGS),
    )


async def fetch_intent_status(token: str) -> IntentStatus | None:
    """Read the application flags, or ``None`` when Discord cannot be reached."""
    headers = {"Authorization": f"Bot {token}"}
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
    try:
        async with (
            aiohttp.ClientSession(timeout=timeout) as session,
            session.get(APPLICATION_URL, headers=headers) as response,
        ):
            response.raise_for_status()
            payload = await response.json()
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        logger.warning("Could not detect privileged intents (%s)", exc)
        return None
    return parse_intent_flags(int(payload.get("flags", 0)))


def build_intents(status: IntentStatus | None) -> discord.Intents:
    """Request the detected intents; fall back to the non-privileged defaults."""
    intents = discord.Intents.default()
    if status is None:
        logger.warning(
            "Starting without privileged intents: mention commands and join messages "
            "will not work. Check the bot token and the Discord API."
        )
        return intents

    intents.members = status.members
    intents.message_content = status.message_content
    if not status.message_content:
        logger.warning(
            "Message Content intent is disabled in the Discord developer portal: "
            "mention commands will not work."
        )
    return intents
