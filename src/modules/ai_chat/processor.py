"""Message processing for the AI chat module."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import discord

from guild_settings import GuildSettings
from modules.ai_chat.client import ChatResult, PollinationsClient, parse_facts
from modules.ai_chat.config import (
    build_system_prompt,
    chunk_message,
    context_budget,
    strip_mention,
    thread_name,
)
from modules.ai_chat.memory import MemoryStore, Turn, make_scope_key
from modules.ai_chat.tools import (
    attachments_from_results,
    enabled_tool_definitions,
    execute_tool,
    parse_arguments,
)

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 4
STREAM_EDIT_INTERVAL = 1.0
FACT_SYSTEM_PROMPT = (
    "Extract durable facts about the user from the exchange. "
    'Reply only as JSON: {"facts": ["short fact", ...]}. '
    "Ignore transient details, questions and anything shorter than 10 characters. "
    "Return at most two facts; return an empty list when nothing is durable."
)
SUMMARY_SYSTEM_PROMPT = (
    "Summarize this Discord conversation for future context. Keep decisions, "
    "preferences, unresolved questions and useful server facts. Be concise, "
    "write in the language of the conversation, and do not invent details."
)


async def _send_files(channel: Any, paths: list[str]) -> None:
    files = []
    try:
        for path in paths[:3]:
            with contextlib.suppress(Exception):
                files.append(discord.File(path))
        if files:
            await channel.send(
                files=files,
                allowed_mentions=discord.AllowedMentions.none(),
            )
    finally:
        for file in files:
            with contextlib.suppress(Exception):
                file.close()
        for path in paths[:3]:
            with contextlib.suppress(OSError):
                import os

                os.unlink(path)


class StreamEditor:
    """Edit one Discord message while the model streams tokens."""

    def __init__(self, channel: Any, *, interval: float = STREAM_EDIT_INTERVAL) -> None:
        self.channel = channel
        self.interval = interval
        self.message: Any | None = None
        self.text = ""
        self.last_edit = 0.0

    async def start(self) -> None:
        self.message = await self.channel.send("…")

    async def append(self, delta: str) -> None:
        if not delta:
            return
        self.text += delta
        if self.message is None:
            return
        now = time.monotonic()
        if now - self.last_edit < self.interval:
            return
        self.last_edit = now
        with contextlib.suppress(Exception):
            await self.message.edit(content=self.text[:2000] or "…")

    async def finish(self, text: str, attachments: list[str]) -> bool:
        if self.message is None:
            return False
        chunks = chunk_message(text)
        try:
            if chunks:
                await self.message.edit(content=chunks[0])
                for chunk in chunks[1:]:
                    await self.channel.send(
                        chunk,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
            elif attachments:
                await self.message.edit(content="Generated image")
            else:
                await self.message.edit(content="No response.")
        except Exception:
            logger.warning("Could not finalize the streamed AI message", exc_info=True)
            return False
        if attachments:
            await _send_files(self.channel, attachments)
        return True


class AIChatProcessor:
    def __init__(
        self,
        bot: Any,
        settings: Any,
        memory: MemoryStore,
        client: PollinationsClient,
    ) -> None:
        self.bot = bot
        self.settings = settings
        self.memory = memory
        self.client = client
        self.guild_settings = GuildSettings(bot.db)
        self._processing: set[int] = set()
        self._thread_locks: dict[int, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task] = set()
        self._cooldowns: dict[tuple[int, int], float] = {}

    def cooldown_remaining(self, guild_id: int, user_id: int, *, now: float | None = None) -> float:
        if self.settings.ai_chat_cooldown <= 0:
            return 0.0
        now = time.monotonic() if now is None else now
        last = self._cooldowns.get((guild_id, user_id), 0.0)
        return max(0.0, self.settings.ai_chat_cooldown - (now - last))

    async def handle_message(self, message: discord.Message) -> None:
        if (
            not self.settings.ai_chat_enabled
            or message.author.bot
            or message.guild is None
            or self.bot.user is None
            or not message.mentions
            or not any(user.id == self.bot.user.id for user in message.mentions)
        ):
            return
        if message.author.id in self._processing:
            return
        if self.cooldown_remaining(message.guild.id, message.author.id) > 0:
            with contextlib.suppress(Exception):
                await message.add_reaction("⏳")
            return

        self._cooldowns[(message.guild.id, message.author.id)] = time.monotonic()
        self._processing.add(message.author.id)
        try:
            channel = message.channel
            if isinstance(channel, discord.Thread):
                parent_mode = await self.memory.get_channel_mode(
                    message.guild.id, channel.parent_id
                )
                if parent_mode == "thread":
                    await self._safe_process(
                        message,
                        channel,
                        make_scope_key(thread_id=channel.id),
                    )
                return

            mode = await self.memory.get_channel_mode(message.guild.id, channel.id)
            if mode is None:
                return
            if mode == "normal":
                await self._safe_process(
                    message,
                    channel,
                    make_scope_key(channel_id=channel.id),
                )
                return

            lock = self._thread_locks.setdefault(channel.id, asyncio.Lock())
            async with lock:
                try:
                    title = (
                        strip_mention(message.content, self.bot.user.id)
                        if self.bot.user
                        else message.content
                    )
                    thread = await message.create_thread(
                        name=thread_name(title or "AI conversation"),
                        auto_archive_duration=1440,
                    )
                except Exception:
                    logger.warning("Could not create an AI chat thread", exc_info=True)
                    thread = channel
            await self._safe_process(
                message,
                thread,
                make_scope_key(
                    thread_id=thread.id if isinstance(thread, discord.Thread) else None,
                    channel_id=channel.id,
                ),
            )
        finally:
            self._processing.discard(message.author.id)

    async def _safe_process(self, message: discord.Message, channel: Any, scope: str) -> None:
        try:
            await self.process(message, channel, scope)
        except Exception:
            logger.exception("AI chat processing failed")
            with contextlib.suppress(Exception):
                await self.send_chunks(
                    channel, "The AI is unavailable right now. Try again in a moment."
                )

    async def process(
        self,
        message: discord.Message,
        channel: Any,
        scope: str,
    ) -> None:
        if message.guild is None:
            return
        guild = message.guild
        user = message.author
        user_text = strip_mention(message.content, self.bot.user.id) if self.bot.user else ""
        query = user_text or "Hello"

        persona = await self.guild_settings.get(guild.id, "ai_chat_persona")
        model_override = await self.guild_settings.get(guild.id, "ai_chat_model")
        facts = await self.memory.facts(guild.id, user.id, 10)
        vector = None
        if self.settings.ai_chat_semantic_memory and self.client.has_key:
            vector = await self.client.embeddings(query)
        knowledge = await self.memory.search_knowledge(guild.id, query, vector=vector, limit=5)
        summary = await self.memory.latest_summary(guild.id, scope)
        system_prompt = build_system_prompt(
            persona,
            guild,
            facts,
            knowledge=[f"{entry.title}: {entry.content[:800]}" for entry in knowledge],
            summary=summary[:2000] if summary else None,
        )
        history = await self._history(scope, query, vector=vector)
        messages: list[dict] = [{"role": "system", "content": system_prompt}]
        messages.extend(history)
        messages.append(
            {
                "role": "user",
                "content": f"[{user.display_name}]: {user_text or 'Hello'}",
            }
        )
        messages = context_budget(messages)

        model = await self.client.model_for(guild.id, model_override)
        started = time.monotonic()
        logger.info(
            "AI chat start guild=%s channel=%s user=%s chars=%d model=%s tools=%s",
            guild.id,
            channel.id,
            user.id,
            len(user_text),
            model,
            self.settings.ai_chat_tools,
        )
        editor = None
        if self.settings.ai_chat_streaming:
            editor = StreamEditor(channel)
            try:
                await editor.start()
            except Exception:
                logger.warning("Could not start streamed AI message", exc_info=True)
                editor = None

        tool_results: list[str] = []
        result = ChatResult(error="not_called")
        async with channel.typing():
            result, tool_results = await self._complete_with_tools(
                messages,
                model=model,
                guild=guild,
                channel=channel,
                user=user,
                on_delta=editor.append if editor else None,
            )

        if result.error:
            logger.warning(
                "AI chat failed guild=%s channel=%s user=%s model=%s error=%s duration=%.0fms",
                guild.id,
                channel.id,
                user.id,
                model,
                result.error,
                (time.monotonic() - started) * 1000,
            )
            error_text = "The AI is unavailable right now. Try again in a moment."
            if editor is None or not await editor.finish(error_text, []):
                await self.send_chunks(channel, error_text)
            return

        logger.info(
            "AI chat done guild=%s channel=%s user=%s model=%s chars=%d tool_calls=%d "
            "duration=%.0fms",
            guild.id,
            channel.id,
            user.id,
            result.model or model,
            len(result.content),
            len(result.tool_calls),
            (time.monotonic() - started) * 1000,
        )
        attachments = attachments_from_results(tool_results)
        if editor is not None:
            finalized = await editor.finish(result.content, attachments)
            if not finalized:
                await self.send_chunks(channel, result.content, attachments=attachments)
        else:
            await self.send_chunks(channel, result.content, attachments=attachments)
        if not result.content.strip():
            return

        turn_id = await self.memory.add_turn(
            guild_id=guild.id,
            channel_id=channel.id,
            thread_id=channel.id if isinstance(channel, discord.Thread) else None,
            scope_key=scope,
            user_id=user.id,
            user_name=user.display_name,
            user_content=user_text or "Hello",
            assistant_content=result.content,
        )
        task = asyncio.create_task(
            self._enrich(
                turn_id=turn_id,
                guild_id=guild.id,
                user_id=user.id,
                user_name=user.display_name,
                user_text=user_text or "Hello",
                answer=result.content,
            )
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _history(
        self, scope: str, query: str, *, vector: list[float] | None = None
    ) -> list[dict]:
        turns: list[Turn] = []
        if vector:
            turns = await self.memory.semantic_turns(scope, vector, limit=5)
        if not turns:
            turns = await self.memory.keyword_turns(scope, query, limit=5)
        recent = await self.memory.recent_turns(scope, self.settings.ai_chat_max_history)
        seen: set[str] = set()
        messages: list[dict] = []
        for turn in [*turns, *recent]:
            if turn.turn_id in seen:
                continue
            seen.add(turn.turn_id)
            messages.append({"role": "user", "content": f"[{turn.user_name}]: {turn.user_content}"})
            messages.append({"role": "assistant", "content": turn.assistant_content})
        return messages

    async def _complete_with_tools(
        self,
        messages: list[dict],
        *,
        model: str,
        guild: Any,
        channel: Any,
        user: Any | None = None,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> tuple[ChatResult, list[str]]:
        tools = (
            enabled_tool_definitions(self.settings)
            if self.settings.ai_chat_tools and self.client.has_key
            else None
        )
        results: list[str] = []
        for _ in range(MAX_TOOL_ROUNDS):
            if on_delta is not None:
                result = await self.client.stream_chat(
                    messages, model=model, tools=tools, on_delta=on_delta
                )
            else:
                result = await self.client.chat(messages, model=model, tools=tools)
            if result.error or not result.tool_calls:
                return result, results
            assistant: dict[str, Any] = {
                "role": "assistant",
                "content": result.content,
                "tool_calls": result.tool_calls,
            }
            messages.append(assistant)
            for call in result.tool_calls:
                function = call.get("function") or {}
                arguments = parse_arguments(function.get("arguments"))
                name = str(function.get("name") or "")
                output = await execute_tool(
                    name,
                    arguments,
                    guild=guild,
                    channel=channel,
                    settings=self.settings,
                    bot=self.bot,
                    user=user,
                    processor=self,
                )
                logger.info(
                    "AI tool guild=%s channel=%s user=%s name=%s keys=%s output_chars=%d",
                    getattr(guild, "id", "unknown"),
                    getattr(channel, "id", "unknown"),
                    getattr(user, "id", "unknown"),
                    name,
                    sorted(arguments),
                    len(output),
                )
                results.append(output)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(call.get("id") or ""),
                        "name": str(function.get("name") or ""),
                        "content": output,
                    }
                )
        return ChatResult(error="tool_limit"), results

    async def summarize(self, scope: str, guild_id: int, limit: int = 30) -> str | None:
        turns = await self.memory.recent_turns(scope, limit)
        if not turns:
            return None
        transcript = "\n".join(
            f"{turn.user_name}: {turn.user_content}\nAssistant: {turn.assistant_content}"
            for turn in turns
        )
        result = await self.client.chat(
            [
                {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": transcript[:12000]},
            ]
        )
        if result.error or not result.content.strip():
            return None
        summary = result.content.strip()[:4000]
        await self.memory.add_summary(guild_id, scope, summary)
        return summary

    async def _enrich(
        self,
        *,
        turn_id: str,
        guild_id: int,
        user_id: int,
        user_name: str,
        user_text: str,
        answer: str,
    ) -> None:
        try:
            if self.settings.ai_chat_semantic_memory and self.client.has_key:
                vector = await self.client.embeddings(f"{user_name}: {user_text}\n{answer}")
                if vector:
                    await self.memory.add_embedding(
                        turn_id, self.settings.pollinations_embedding_model, vector
                    )
            if self.settings.ai_chat_extract_facts:
                content = await self.client.json_completion(
                    [
                        {"role": "system", "content": FACT_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": f"User ({user_name}): {user_text}\nAssistant: {answer}",
                        },
                    ]
                )
                for fact in parse_facts(content or ""):
                    await self.memory.add_fact(guild_id, user_id, fact, turn_id)
        except Exception:
            logger.debug("AI chat enrichment failed", exc_info=True)

    async def send_chunks(
        self,
        channel: Any,
        text: str,
        *,
        attachments: list[str] | None = None,
    ) -> None:
        chunks = chunk_message(text)
        attachments = attachments or []
        if not chunks and not attachments:
            return
        if not chunks:
            chunks = ["Generated image"]
        for index, chunk in enumerate(chunks):
            files = []
            if index == len(chunks) - 1:
                for path in attachments[:3]:
                    with contextlib.suppress(Exception):
                        files.append(discord.File(path))
            try:
                await channel.send(
                    chunk,
                    files=files,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            finally:
                for file in files:
                    with contextlib.suppress(Exception):
                        file.close()
        for path in attachments[:3]:
            with contextlib.suppress(OSError):
                import os

                os.unlink(path)
