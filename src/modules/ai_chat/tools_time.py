"""Current time tool."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


async def time_now(timezone: str = "Europe/Paris") -> str:
    timezone = timezone.strip() or "Europe/Paris"
    try:
        zone = ZoneInfo(timezone)
    except ZoneInfoNotFoundError:
        return json.dumps({"error": f"Unknown timezone: {timezone}"})
    current = datetime.now(zone)
    return json.dumps(
        {
            "timezone": timezone,
            "iso": current.isoformat(),
            "date": current.strftime("%Y-%m-%d"),
            "time": current.strftime("%H:%M:%S"),
            "human": current.strftime("%A %d %B %Y at %H:%M %Z"),
        },
        ensure_ascii=False,
    )
