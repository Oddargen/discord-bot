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
from modules.ai_chat.tools import (
    TOOL_DEFINITIONS,
    attachments_from_results,
    enabled_tool_definitions,
)
from modules.ai_chat.tools_discord import discord_search
from modules.ai_chat.tools_math import safe_eval_math
from modules.ai_chat.tools_web import web_search


async def test_migrations_and_settings(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    rows = await database.fetchall("SELECT name FROM sqlite_master WHERE type = 'table'")
    tables = {row["name"] for row in rows}
    assert {
        "ai_chat_channels",
        "ai_chat_turns",
        "ai_chat_facts",
        "ai_chat_embeddings",
        "ai_chat_summaries",
        "ai_chat_knowledge",
    } <= tables
    settings = Settings(
        DISCORD_TOKEN="test",
        POLLINATIONS_API_KEY="secret",
        TAVILY_API_KEY="tavily",
        BRAVE_SEARCH_API_KEY="brave",
        AI_CHAT_COOLDOWN="2",
    )
    assert settings.pollinations_key_value == "secret"
    assert settings.tavily_key_value == "tavily"
    assert settings.brave_search_key_value == "brave"
    assert settings.ai_chat_cooldown == 2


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
    facts = await store.list_facts(1, 2)
    assert [fact.fact for fact in facts] == ["Alice likes tea"]
    assert await store.delete_fact(1, 2, facts[0].id) is True
    assert await store.list_facts(1, 2) == []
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
        "web_search",
        "time_now",
        "weather",
        "wikipedia",
        "read_url",
        "reminder",
        "server_stats",
        "ticket_lookup",
        "github_lookup",
        "member_info",
        "tag_lookup",
        "custom_command_lookup",
        "thread_summary",
    }
    prompt = build_system_prompt(
        "Persona", Guild(), [], knowledge=["Rule: be nice"], summary="They discussed tea."
    )
    assert "be nice" in prompt
    assert "discussed tea" in prompt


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


async def test_summaries_and_knowledge(database) -> None:
    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    scope = make_scope_key(channel_id=10)
    await store.add_summary(1, scope, "They chose tea.")
    assert await store.latest_summary(1, scope) == "They chose tea."
    assert await store.clear_scope(scope) == 0
    assert await store.latest_summary(1, scope) is None

    assert await store.add_knowledge(1, "manual", "Rules", "Be nice to everyone", [1.0, 0.0])
    assert not await store.add_knowledge(1, "manual", "Rules", "Be nice to everyone", [1.0, 0.0])
    assert await store.count_knowledge(1) == 1
    hits = await store.search_knowledge(1, "nice", vector=[1.0, 0.0])
    assert hits[0].title == "Rules"
    assert (await store.search_knowledge(1, "everyone"))[0].content == "Be nice to everyone"
    entries = await store.list_knowledge(1)
    assert await store.delete_knowledge(1, entries[0].id) is True
    assert await store.clear_knowledge(1) == 0


def test_web_tool_configuration() -> None:
    settings = Settings(DISCORD_TOKEN="test", MONITOR_ENABLED="false")
    assert "web_search" not in {
        item["function"]["name"] for item in enabled_tool_definitions(settings)
    }
    settings = Settings(DISCORD_TOKEN="test", TAVILY_API_KEY="key")
    assert "web_search" in {item["function"]["name"] for item in enabled_tool_definitions(settings)}


async def test_web_search_without_key() -> None:
    payload = json.loads(await web_search("hello"))
    assert "error" in payload


async def test_stream_parser() -> None:
    from modules.ai_chat.client import PollinationsClient

    class Content:
        def __aiter__(self):
            async def lines():
                for line in [
                    b'data: {"choices":[{"delta":{"content":"Bon"}}]}',
                    b'data: {"choices":[{"delta":{"content":"jour"}}]}',
                    b"data: [DONE]",
                ]:
                    yield line

            return lines()

    class Response:
        content = Content()

    settings = Settings(DISCORD_TOKEN="test", MONITOR_ENABLED="false")
    client = PollinationsClient(settings)
    deltas: list[str] = []

    async def on_delta(value: str) -> None:
        deltas.append(value)

    content, tool_calls = await client._consume_stream(Response(), on_delta)
    assert content == "Bonjour"
    assert deltas == ["Bon", "jour"]
    assert tool_calls == []


async def test_web_search_tavily_payload() -> None:
    class Response:
        def __init__(self, payload):
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            return None

        async def json(self):
            return self.payload

    class Session:
        def __init__(self, payload):
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def post(self, *args, **kwargs):
            return Response(self.payload)

    payload = {"results": [{"title": "Example", "url": "https://example.com", "content": "Hi"}]}
    result = json.loads(
        await web_search(
            "example",
            tavily_key="key",
            session_factory=lambda **kwargs: Session(payload),
        )
    )
    assert result["results"] == [
        {"title": "Example", "url": "https://example.com", "snippet": "Hi"}
    ]


def test_processor_cooldown() -> None:
    from config import Settings
    from modules.ai_chat.processor import AIChatProcessor

    class Bot:
        db = object()

    settings = Settings(DISCORD_TOKEN="test", AI_CHAT_COOLDOWN="5")
    processor = AIChatProcessor(Bot(), settings, object(), object())
    assert processor.cooldown_remaining(1, 2, now=100) == 0
    processor._cooldowns[(1, 2)] = 100
    assert processor.cooldown_remaining(1, 2, now=102) == 3
    assert processor.cooldown_remaining(1, 2, now=106) == 0


async def test_stream_editor_and_process(database) -> None:
    from config import Settings
    from guild_settings import GuildSettings
    from modules.ai_chat.client import ChatResult
    from modules.ai_chat.processor import AIChatProcessor, StreamEditor

    class Message:
        def __init__(self):
            self.content = "<@999> hello"
            self.edits = []
            self.deleted = False

        async def edit(self, content):
            self.edits.append(content)

    class Channel:
        id = 10

        def __init__(self):
            self.sent = []
            self.messages = []

        async def send(self, content, **kwargs):
            message = Message()
            message.content = content
            self.sent.append(content)
            self.messages.append(message)
            return message

        def typing(self):
            class Typing:
                async def __aenter__(self):
                    return self

                async def __aexit__(self, *args):
                    return None

            return Typing()

    class Bot:
        def __init__(self):
            self.db = database
            self.user = type("User", (), {"id": 999})()

    class Guild:
        id = 1
        name = "Server"
        description = "Desc"
        member_count = 3
        emojis = ()

    class Author:
        id = 2
        display_name = "Alice"

    class MessageIn:
        content = "<@999> hello"
        guild = Guild()
        author = Author()

    class Client:
        has_key = False

        async def model_for(self, guild_id, override):
            return "m"

        async def chat(self, messages, *, model=None, tools=None):
            return ChatResult(content="Bonjour")

        async def stream_chat(self, messages, *, model=None, tools=None, on_delta=None):
            if on_delta is not None:
                await on_delta("Bonjour")
            return ChatResult(content="Bonjour")

    settings = Settings(
        DISCORD_TOKEN="test",
        AI_CHAT_COOLDOWN="0",
        AI_CHAT_STREAMING="true",
        AI_CHAT_EXTRACT_FACTS="false",
        AI_CHAT_SEMANTIC_MEMORY="false",
    )
    await database.migrate("ai_chat", MIGRATIONS)
    await GuildSettings(database).ensure_schema()
    processor = AIChatProcessor(Bot(), settings, MemoryStore(database), Client())
    channel = Channel()
    await processor.process(MessageIn(), channel, make_scope_key(channel_id=10))
    assert channel.sent == ["…"]
    assert channel.messages[0].edits[-1] == "Bonjour"

    editor = StreamEditor(channel, interval=0)
    await editor.start()
    await editor.append("Hel")
    await editor.finish("Hello", [])
    assert channel.messages[-1].edits[-1] == "Hello"


async def test_time_and_weather_labels() -> None:
    from modules.ai_chat.tools_time import time_now
    from modules.ai_chat.tools_weather import _label

    payload = json.loads(await time_now("Europe/Paris"))
    assert payload["timezone"] == "Europe/Paris"
    assert payload["date"]
    assert "Unknown timezone" in json.loads(await time_now("Not/AZone"))["error"]
    assert _label(0) == "ciel dégagé"
    assert _label(9999).startswith("code météo")


async def test_read_url_blocks_private_addresses() -> None:
    from modules.ai_chat.tools_url import read_url

    for url in ("http://127.0.0.1:8080", "http://localhost/admin", "http://[::1]/"):
        payload = json.loads(await read_url(url))
        assert "error" in payload


async def test_reminder_store_and_tool(database) -> None:
    from datetime import UTC, datetime, timedelta

    from modules.ai_chat.tools_reminder import reminder

    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    guild = type("Guild", (), {"id": 1})()
    channel = type("Channel", (), {"id": 2})()
    user = type("User", (), {"id": 3})()
    when = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    created = json.loads(
        await reminder(
            "create",
            memory=store,
            guild=guild,
            channel=channel,
            user=user,
            text="boire du thé",
            when=when,
        )
    )
    assert created["id"] > 0
    listed = json.loads(
        await reminder("list", memory=store, guild=guild, channel=channel, user=user)
    )
    assert listed["reminders"][0]["text"] == "boire du thé"
    cancelled = json.loads(
        await reminder(
            "cancel",
            memory=store,
            guild=guild,
            channel=channel,
            user=user,
            reminder_id=created["id"],
        )
    )
    assert cancelled["cancelled"] is True


async def test_server_lookup_tools(database) -> None:
    from modules.ai_chat.tools_server import (
        custom_command_lookup,
        member_info,
        server_stats,
        tag_lookup,
        ticket_lookup,
    )
    from modules.custom.migrations import MIGRATIONS as CUSTOM_MIGRATIONS
    from modules.custom.repository import CustomRepository
    from modules.stats.migrations import MIGRATIONS as STATS_MIGRATIONS
    from modules.tags.migrations import MIGRATIONS as TAGS_MIGRATIONS
    from modules.tags.repository import TagRepository
    from modules.tickets.migrations import MIGRATIONS as TICKETS_MIGRATIONS
    from modules.tickets.repository import TicketRepository

    await database.migrate("stats", STATS_MIGRATIONS)
    await database.migrate("tickets", TICKETS_MIGRATIONS)
    await database.migrate("tags", TAGS_MIGRATIONS)
    await database.migrate("custom", CUSTOM_MIGRATIONS)
    await TagRepository(database).create(1, "regles", "Pas de spam", 2)
    await CustomRepository(database).add_command(1, "site", "https://example.com", 2)
    await TicketRepository(database).create(1, 10, 2, 1)

    class Role:
        name = "Membre"

    class Member:
        id = 2
        name = "alice"
        display_name = "Alice"
        bot = False
        status = "online"
        joined_at = None
        created_at = __import__("datetime").datetime.now(__import__("datetime").UTC)
        roles = [Role()]  # noqa: RUF012

    member = Member()

    class Guild:
        id = 1
        member_count = 3
        text_channels = []  # noqa: RUF012
        voice_channels = []  # noqa: RUF012
        roles = []  # noqa: RUF012
        premium_subscription_count = 0
        members = [member]  # noqa: RUF012

        def get_member(self, user_id):
            return member if user_id == member.id else None

    class Bot:
        pass

    bot = Bot()
    bot.db = database
    guild = Guild()
    channel = type("Channel", (), {"id": 10})()
    user = type("User", (), {"id": 2})()
    stats = json.loads(await server_stats(bot, guild))
    assert stats["current"]["members"] == 3
    tickets = json.loads(await ticket_lookup(bot, guild, channel, user, "current"))
    assert tickets["ticket"]["number"] == 1
    tags = json.loads(await tag_lookup(bot, guild, "regles"))
    assert tags["content"] == "Pas de spam"
    commands = json.loads(await custom_command_lookup(bot, guild, "site"))
    assert commands["response"] == "https://example.com"
    members = json.loads(await member_info(guild, "2"))
    assert members["results"][0]["display_name"] == "Alice"


async def test_thread_summary() -> None:
    from modules.ai_chat.tools_thread import thread_summary

    class Processor:
        async def summarize(self, scope, guild_id, limit=30):
            return f"summary:{scope}:{guild_id}:{limit}"

    class Guild:
        id = 1

    class Channel:
        id = 10

    summary = json.loads(await thread_summary(Processor(), Guild(), Channel(), 12))
    assert "summary:" in summary["summary"]


async def test_reminder_service_delivers_due(database) -> None:
    from datetime import UTC, datetime, timedelta

    from modules.ai_chat.reminders import ReminderService

    await database.migrate("ai_chat", MIGRATIONS)
    store = MemoryStore(database)
    await store.add_reminder(
        1,
        2,
        3,
        "boire du thé",
        (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
    )

    class Channel:
        def __init__(self):
            self.sent = []

        async def send(self, content, allowed_mentions=None):
            self.sent.append(content)

    channel = Channel()

    class Bot:
        def get_channel(self, channel_id):
            return channel

    service = ReminderService(Bot(), store)
    assert await service.deliver_due() == 1
    assert "boire du thé" in channel.sent[0]
    assert await store.list_reminders(1, 3) == []


async def test_model_select_changes_the_guild_model() -> None:
    from types import SimpleNamespace

    from modules.ai_chat.cog import ModelSelect

    class Settings:
        def __init__(self):
            self.saved = None

        async def set(self, guild_id, key, value):
            self.saved = (guild_id, key, value)

    class Cog:
        settings = Settings()

    cog = Cog()
    select = ModelSelect(cog, ["model-a", "model-b"], "model-a")
    assert [option.value for option in select.options] == ["model-a", "model-b"]
    assert select.options[0].default is True

    class Response:
        def __init__(self):
            self.kwargs = None

        async def edit_message(self, **kwargs):
            self.kwargs = kwargs

    response = Response()
    interaction = SimpleNamespace(
        user=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=True)),
        guild=SimpleNamespace(id=7),
        response=response,
    )
    select._values = ["model-b"]
    await select.callback(interaction)
    assert cog.settings.saved == (7, "ai_chat_model", "model-b")
    assert response.kwargs["view"] is None


async def test_model_command_opens_the_picker() -> None:
    from types import SimpleNamespace

    from modules.ai_chat.cog import AIChatCog, ModelSelectView

    class Settings:
        async def get(self, guild_id, key):
            return None

    class Client:
        async def model_for(self, guild_id, override):
            return "model-a"

        async def catalog(self, *, limit=25):
            return ["model-b"]

    class Response:
        def __init__(self):
            self.kwargs = None

        async def send_message(self, **kwargs):
            self.kwargs = kwargs

    response = Response()
    interaction = SimpleNamespace(
        guild=SimpleNamespace(id=7),
        response=response,
    )
    cog = object.__new__(AIChatCog)
    cog.settings = Settings()
    cog.client = Client()
    await AIChatCog.model_command.callback(cog, interaction)
    assert isinstance(response.kwargs["view"], ModelSelectView)
    assert response.kwargs["ephemeral"] is True
