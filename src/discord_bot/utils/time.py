"""Duration parsing for commands such as timeouts and reminders."""

from __future__ import annotations

import re
from datetime import timedelta

_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_DURATION_PATTERN = re.compile(r"(\d+)([smhdw])", re.IGNORECASE)


class DurationError(ValueError):
    """Raised when a duration string cannot be parsed."""


def parse_duration(value: str) -> timedelta:
    """Parse strings like ``30s``, ``10m``, ``2h30m`` or ``1d`` into a timedelta."""
    compact = value.strip().lower().replace(" ", "")
    if not compact:
        raise DurationError("Duration cannot be empty.")

    parts = _DURATION_PATTERN.findall(compact)
    if not parts or "".join(f"{amount}{unit}" for amount, unit in parts) != compact:
        raise DurationError(
            "Invalid duration. Use a format such as `30s`, `10m`, `2h`, `1d` or `1w`."
        )

    seconds = sum(int(amount) * _UNIT_SECONDS[unit] for amount, unit in parts)
    if seconds <= 0:
        raise DurationError("Duration must be greater than zero.")
    return timedelta(seconds=seconds)


def format_duration(delta: timedelta) -> str:
    """Render a timedelta as a compact human-readable string."""
    total = int(delta.total_seconds())
    if total <= 0:
        return "0s"
    chunks: list[str] = []
    for unit, factor in (("w", 604800), ("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        amount, total = divmod(total, factor)
        if amount:
            chunks.append(f"{amount}{unit}")
    return " ".join(chunks)
