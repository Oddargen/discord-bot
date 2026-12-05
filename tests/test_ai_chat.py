"""AI chat persistence, client helpers, tools and rendering."""

from __future__ import annotations

import json
from pathlib import Path

from config import Settings
from modules.ai_chat.client import (
    is_chat,
    is_free,
    is_healthy,
    parse_facts,
    select_models,
)
from modules.ai_chat.config import (
    build_system_prompt,
    chunk_message,
    context_budget,
    strip_mention,
    thread_name,
)
from modules.ai_chat.memory import MemoryStore, cosine, make_scope_key
from modules.ai_chat.migrations import MIGRATIONS
from modules.ai_chat.render import render_visual
from modules.ai_chat.tools import TOOL_DEFINITIONS, attachments_from_results
from modules.ai_chat.tools_discord import discord_search
from modules.ai_chat.tools_math import safe_eval_math


async def test_migrations_and_settings(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    rows = await database.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    tables = {row["name"] for row in rows}
    assert {"ai_chat_channels", "ai_chat_turns", "ai_chat_facts", "ai_chat_embeddings"} <= tables
    settings = Settings(DISCORD_TOKEN="test", POLLINATIONS_API_KEY="secret")
    assert settings.pollinations_key_value == "secret"


async def test_channel_modes(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    assert await store.get_channel_mode(1, 10) is None
    await store.set_channel_mode(1, 10, "normal")
    await store.set_channel_mode(1, 11, "thread")
    assert await store.get_channel_mode(1, 10) == "normal"
    assert await store.list_channels(1) == {10: "normal", 11: "thread"}
    assert await store.remove_channel(1, 10) is True
    assert await store.remove_channel(1, 10) is False


async def test_turns_are_scoped_and_clearable(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    scope = make_scope_key(channel_id=10)
    first = await store.add_turn(
        guild_id=1,
        channel_id=10,
        thread_id=None,
        scope_key=scope,
        user_id=2,
        user_name="Alice",
        user_content="hello",
        assistant_content="hi",
    )
    await store.add_turn(
        guild_id=1,
        channel_id=11,
        thread_id=None,
        scope_key=make_scope_key(channel_id=11),
        user_id=2,
        user_name="Alice",
        user_content="other",
        assistant_content="other",
    )
    turns = await store.recent_turns(scope)
    assert [turn.turn_id for turn in turns] == [first]
    assert await store.count_turns(scope) == 1
    assert await store.forget_turn(first) is True
    assert await store.count_turns(scope) == 0
    assert await store.forget_turn(first) is False


async def test_facts_and_embeddings(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    scope = make_scope_key(thread_id=20)
    turn_id = await store.add_turn(
        guild_id=1,
        channel_id=10,
        thread_id=20,
        scope_key=scope,
        user_id=2,
        user_name="Alice",
        user_content="I like tea",
        assistant_content="Noted",
    )
    assert await store.add_fact(1, 2, "Alice likes tea", turn_id) is True
    assert await store.add_fact(1, 2, "Alice likes tea", turn_id) is False
    assert await store.facts(1, 2) == ["Alice likes tea"]
    await store.add_embedding(turn_id, "model", [1.0, 0.0])
    hits = await store.semantic_turns(scope, [1.0, 0.0])
    assert [turn.turn_id for turn in hits] == [turn_id]
    assert await store.clear_scope(scope) == 1


def test_cosine() -> None:
    assert cosine([1, 0], [1, 0]) == 1
    assert cosine([1, 0], [0, 1]) == 0
    assert cosine([], [1]) == 0


def test_model_filters_and_selection() -> None:
    free = {
        "id": "free",
        "category": "text",
        "supported_endpoints": ["/v1/chat/completions"],
        "pricing": {"currency": "pollen"},
        "health": {"status": "healthy", "success_rate": 99, "requests": 10},
        "tools": True,
    }
    paid = {
        **free,
        "id": "paid",
        "pricing": {"promptTextTokens": "0.1"},
    }
    agent = {**free, "id": "agent", "agent": True}
    unhealthy = {**free, "id": "bad", "health": {"status": "down", "success_rate": 10}}
    assert is_free(free)
    assert not is_free(paid)
    assert not is_free(agent)
    assert is_healthy(free)
    assert not is_healthy(unhealthy)
    assert is_chat(free)
    assert select_models([paid, unhealthy, agent, free]) == ["free"]


def test_parse_facts() -> None:
    assert parse_facts('```json\n{"facts": ["Alice likes tea"]}\n```') == ["Alice likes tea"]
    assert parse_facts('{"facts": ["short", "Bob lives in Paris"]}') == ["Bob lives in Paris"]
    assert parse_facts("not json") == []


def test_text_helpers() -> None:
    assert strip_mention("<@123> hello", 123) == "hello"
    assert strip_mention("<@!123> hello", 123) == "hello"
    assert thread_name("  a\n b  ") == "a b"
    assert thread_name("x" * 120).endswith("…")
    chunks = chunk_message("word " * 800)
    assert all(len(chunk) <= 2000 for chunk in chunks)
    assert "".join(chunks).replace(" ", "") == ("word " * 800).replace(" ", "")
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": "x" * 500} for _ in range(30)
    ]
    assert len(context_budget(messages, max_chars=1200)) < len(messages)


def test_system_prompt_and_tool_definitions() -> None:
    class Guild:
        name = "Server"
        description = "Desc"
        member_count = 10
        emojis = ()

    prompt = build_system_prompt("Persona", Guild(), ["Alice likes tea"])
    assert "Persona" in prompt
    assert "Server" in prompt
    assert "Alice likes tea" in prompt
    assert {item["function"]["name"] for item in TOOL_DEFINITIONS} == {
        "safe_eval_math",
        "discord_search",
        "render_visual",
    }


def test_safe_math() -> None:
    assert safe_eval_math("2 + 3 * 4") == "14"
    assert safe_eval_math("sqrt(9)") == "3"
    assert safe_eval_math("__import__('os')").startswith("Error:")
    assert safe_eval_math("(1).__class__").startswith("Error:")


async def test_discord_search() -> None:
    class Role:
        id = 3
        name = "Moderator"
        members = [1, 2]  # noqa: RUF012

    class Channel:
        id = 10
        name = "general"
        type = type("Type", (), {"name": "text"})()
        category = None

        async def history(self, limit=10):
            for index in range(2):
                yield type(
                    "Message",
                    (),
                    {
                        "id": index,
                        "author": type("Author", (), {"display_name": "Alice"})(),
                        "content": "hello" if index == 0 else "bye",
                        "created_at": "2026-01-01",
                    },
                )()

    class Guild:
        id = 1
        members = []  # noqa: RUF012
        channels = [Channel()]  # noqa: RUF012
        roles = [Role()]  # noqa: RUF012
        threads = []  # noqa: RUF012

        def get_channel(self, channel_id):
            return self.channels[0] if channel_id == 10 else None

    result = json.loads(await discord_search(Guild(), Channel(), "roles", query="mod"))
    assert result["results"][0]["name"] == "Moderator"
    result = json.loads(await discord_search(Guild(), Channel(), "history", query="hello"))
    assert result["results"][0]["content"] == "hello"


async def test_render_visual(tmp_path, monkeypatch) -> None:
    import modules.ai_chat.render as render

    monkeypatch.setattr(render, "_path", lambda: tmp_path / "chart.png")
    result = json.loads(await render_visual("table", "T", {"headers": ["A"], "rows": [["1"]]}))
    assert result["success"] is True
    assert Path(result["image_path"]).stat().st_size > 0
    result = json.loads(await render_visual("line", "T", {"values": [1, 2, 3]}))
    assert result["success"] is True
    result = json.loads(await render_visual("nope", "T", {}))
    assert "error" in result


def test_attachments_from_results() -> None:
    assert attachments_from_results([json.dumps({"image_path": "/tmp/a.png"})]) == ["/tmp/a.png"]
    assert attachments_from_results(["not json"]) == []


async def test_processor_send_chunks_and_tool_loop(database) -> None:
    from config import Settings
    from modules.ai_chat.client import ChatResult
    from modules.ai_chat.processor import AIChatProcessor

    class Bot:
        db = database
        user = None

    class Channel:
        sent = []  # noqa: RUF012

        async def send(self, content, files=None, allowed_mentions=None):
            self.sent.append(content)

    class Client:
        has_key = True

        def __init__(self):
            self.calls = 0

        async def chat(self, messages, *, model=None, tools=None):
            self.calls += 1
            if self.calls == 1:
                return ChatResult(
                    content="",
                    tool_calls=[
                        {
                            "id": "1",
                            "type": "function",
                            "function": {
                                "name": "safe_eval_math",
                                "arguments": '{"expression": "2+2"}',
                            },
                        }
                    ],
                )
            return ChatResult(content="4")

    settings = Settings(DISCORD_TOKEN="test", MONITOR_ENABLED="false")
    processor = AIChatProcessor(Bot(), settings, MemoryStore(database), Client())
    channel = Channel()
    await processor.send_chunks(channel, "x" * 4500)
    assert len(channel.sent) == 3
    result, tool_results = await processor._complete_with_tools(
        [{"role": "user", "content": "2+2"}], model="m", guild=object(), channel=channel
    )
    assert result.content == "4"
    assert tool_results == ["4"]
