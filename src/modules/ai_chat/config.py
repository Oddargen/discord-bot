"""Prompt and text helpers for the AI chat module."""

from __future__ import annotations

import json
import re

DEFAULT_PERSONA = (
    "You are Oddargen, a helpful Discord assistant. Answer in the user's language. "
    "Be concise, use Markdown, and avoid headings unless they are necessary. "
    "Never invent server facts: use the available tools when you need them."
)


def build_system_prompt(
    persona: str | None,
    guild: object,
    facts: list[str],
    *,
    knowledge: list[str] | None = None,
    summary: str | None = None,
) -> str:
    lines = [persona.strip() if persona and persona.strip() else DEFAULT_PERSONA]
    name = getattr(guild, "name", "this server")
    description = getattr(guild, "description", None) or ""
    members = getattr(guild, "member_count", None)
    emojis = getattr(guild, "emojis", ()) or ()
    lines.append(f"Server: {name}")
    if description:
        lines.append(f"Server description: {description}")
    if members is not None:
        lines.append(f"Member count: {members}")
    if emojis:
        lines.append("Custom emojis: " + ", ".join(str(emoji) for emoji in list(emojis)[:40]))
    if facts:
        lines.append(
            "Known facts about the current user:\n" + "\n".join(f"- {fact}" for fact in facts)
        )
    if summary:
        lines.append("Summary of earlier conversation:\n" + summary)
    if knowledge:
        lines.append(
            "Server knowledge (use it when relevant):\n"
            + "\n".join(f"- {item}" for item in knowledge)
        )
    lines.append(
        "Use safe_eval_math for arithmetic, discord_search for server information, "
        "and render_visual when a chart or table would answer better than text."
    )
    return "\n\n".join(lines)


def strip_mention(content: str, bot_user_id: int) -> str:
    return re.sub(rf"<@!?{bot_user_id}>", "", content).strip()


def thread_name(content: str, max_length: int = 100) -> str:
    text = " ".join(content.split())
    if len(text) > max_length:
        text = text[: max_length - 1].rstrip() + "…"
    return text or "AI conversation"


def chunk_message(text: str, limit: int = 2000) -> list[str]:
    if not text:
        return []
    remaining = text
    chunks: list[str] = []
    while len(remaining) > limit:
        window = remaining[:limit]
        split = max(window.rfind("\n"), window.rfind(" "))
        if split < limit // 2:
            split = limit
        chunks.append(remaining[:split].rstrip())
        remaining = remaining[split:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def context_budget(messages: list[dict], max_chars: int = 12000) -> list[dict]:
    def size(items: list[dict]) -> int:
        return len(json.dumps(items, ensure_ascii=False))

    if size(messages) <= max_chars:
        return messages
    result = list(messages)
    while size(result) > max_chars and any(item.get("role") != "system" for item in result):
        for index, item in enumerate(result):
            if item.get("role") != "system":
                del result[index]
                break
    return result
