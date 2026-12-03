"""Text helpers shared by modules."""

from __future__ import annotations

import re

_PLACEHOLDER_PATTERN = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


def render_template(template: str, **values: object) -> str:
    """Replace known ``{placeholders}`` and leave unknown ones untouched.

    Unlike ``str.format`` this never raises on unknown keys or stray braces,
    which matters because templates are written by server administrators.
    """

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return str(values[key]) if key in values else match.group(0)

    return _PLACEHOLDER_PATTERN.sub(replace, template)


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    """Shorten ``text`` to ``limit`` characters, including the suffix."""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if len(suffix) >= limit:
        return suffix[:limit]
    return text[: limit - len(suffix)].rstrip() + suffix
