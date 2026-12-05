"""Pure message checks used by automod."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque

from modules.automod.repository import AutomodConfig

INVITE_RE = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[A-Za-z0-9-]+", re.I)
URL_RE = re.compile(r"https?://[^\s<>()]+", re.I)


def has_invite(content: str) -> bool:
    return bool(INVITE_RE.search(content))


def has_link(content: str) -> bool:
    return bool(URL_RE.search(content))


def caps_ratio(content: str) -> float:
    letters = [char for char in content if char.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for char in letters if char.isupper()) / len(letters)


def detect_violations(
    content: str,
    *,
    mention_count: int,
    mention_everyone: bool,
    config: AutomodConfig,
) -> list[str]:
    violations: list[str] = []
    if config.invites_enabled and has_invite(content):
        violations.append("invite link")
    if config.links_enabled and has_link(content):
        violations.append("link")
    if config.mentions_enabled and (mention_everyone or mention_count >= config.mention_limit):
        violations.append("mass mention")
    if (
        config.caps_enabled
        and len(content) >= config.caps_min_length
        and caps_ratio(content) >= config.caps_percent / 100
    ):
        violations.append("excessive caps")
    return violations


class SpamTracker:
    """Small in-memory sliding window, keyed by guild and user."""

    def __init__(self) -> None:
        self._events: dict[tuple[int, int], deque[float]] = defaultdict(deque)

    def hit(
        self,
        guild_id: int,
        user_id: int,
        *,
        limit: int,
        window: int,
        now: float | None = None,
    ) -> bool:
        current = time.monotonic() if now is None else now
        events = self._events[(guild_id, user_id)]
        cutoff = current - window
        while events and events[0] < cutoff:
            events.popleft()
        events.append(current)
        return len(events) >= limit

    def reset(self, guild_id: int, user_id: int) -> None:
        self._events.pop((guild_id, user_id), None)
