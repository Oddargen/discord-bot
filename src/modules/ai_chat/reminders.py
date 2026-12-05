"""Background delivery of AI chat reminders."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any

import discord

from modules.ai_chat.memory import MemoryStore

logger = logging.getLogger(__name__)
POLL_SECONDS = 30


class ReminderService:
    def __init__(self, bot: Any, memory: MemoryStore) -> None:
        self.bot = bot
        self.memory = memory
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task
        self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await self.deliver_due()
            except Exception:
                logger.exception("Reminder delivery failed")
            await asyncio.sleep(POLL_SECONDS)

    async def deliver_due(self) -> int:
        now = datetime.now(UTC).isoformat()
        delivered = 0
        for reminder in await self.memory.due_reminders(now):
            channel = self.bot.get_channel(reminder.channel_id)
            if channel is None:
                with contextlib.suppress(Exception):
                    channel = await self.bot.fetch_channel(reminder.channel_id)
            message = f"<@{reminder.user_id}> ⏰ {reminder.text}"
            try:
                if channel is not None:
                    await channel.send(
                        message,
                        allowed_mentions=discord.AllowedMentions(users=True),
                    )
                else:
                    user = self.bot.get_user(reminder.user_id)
                    if user is None:
                        user = await self.bot.fetch_user(reminder.user_id)
                    await user.send(message)
            except Exception:
                logger.warning("Could not deliver reminder %s", reminder.id, exc_info=True)
            finally:
                await self.memory.mark_reminder_delivered(reminder.id)
            delivered += 1
        return delivered
