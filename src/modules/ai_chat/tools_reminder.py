"""Reminder create/list/cancel tool."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from modules.ai_chat.memory import MemoryStore

MAX_DAYS = 30


def _parse_when(value: str) -> datetime | None:
    value = value.strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


async def reminder(
    action: str,
    *,
    memory: MemoryStore,
    guild: Any,
    channel: Any,
    user: Any,
    text: str = "",
    when: str = "",
    reminder_id: int | None = None,
) -> str:
    action = action.strip().lower()
    if action == "create":
        text = text.strip()
        if not text or len(text) > 500:
            return json.dumps({"error": "text must be between 1 and 500 characters"})
        due = _parse_when(when)
        if due is None:
            return json.dumps({"error": "when must be an ISO 8601 date and time with a timezone"})
        now = datetime.now(UTC)
        if due <= now:
            return json.dumps({"error": "when must be in the future"})
        if due > now + timedelta(days=MAX_DAYS):
            return json.dumps({"error": f"when must be within {MAX_DAYS} days"})
        identifier = await memory.add_reminder(
            guild.id,
            channel.id,
            user.id,
            text,
            due.isoformat(),
        )
        return json.dumps(
            {
                "id": identifier,
                "text": text,
                "due_at": due.isoformat(),
                "message": "Reminder created.",
            },
            ensure_ascii=False,
        )
    if action == "list":
        reminders = await memory.list_reminders(guild.id, user.id)
        return json.dumps(
            {
                "reminders": [
                    {"id": item.id, "text": item.text, "due_at": item.due_at} for item in reminders
                ]
            },
            ensure_ascii=False,
        )
    if action == "cancel":
        if reminder_id is None:
            return json.dumps({"error": "reminder_id is required"})
        removed = await memory.cancel_reminder(guild.id, user.id, int(reminder_id))
        return json.dumps(
            {"cancelled": removed, "id": int(reminder_id)},
            ensure_ascii=False,
        )
    return json.dumps({"error": f"Unknown action: {action}"})
