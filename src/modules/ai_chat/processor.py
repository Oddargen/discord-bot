"""Message processing for the AI chat module."""

from __future__ import annotations

import asyncio
import contextlib
import logging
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
    TOOL_DEFINITIONS,
    attachments_from_results,
    execute_tool,
    parse_arguments,
)

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 4
FACT_SYSTEM_PROMPT = (
    "Extract durable facts about the user from the exchange. "
    'Reply only as JSON: {"facts": ["short fact", ...]}. '
    "Ignore transient details, questions and anything shorter than 10 characters. "
    "Return at most two facts; return an empty list when nothing is durable."
)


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
                    thread = await message.create_thread(
                        name=thread_name(message.content),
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
        persona = await self.guild_settings.get(guild.id, "ai_chat_persona")
        model_override = await self.guild_settings.get(guild.id, "ai_chat_model")
        facts = await self.memory.facts(guild.id, user.id, 10)
        system_prompt = build_system_prompt(persona, guild, facts)
        history = await self._history(scope, user_text or "Hello")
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
        tool_results: list[str] = []
        result = ChatResult(error="not_called")
        async with channel.typing():
            result, tool_results = await self._complete_with_tools(
                messages,
                model=model,
                guild=guild,
                channel=channel,
            )
        if result.error:
            logger.warning("AI chat failed: %s", result.error)
            await self.send_chunks(
                channel, "The AI is unavailable right now. Try again in a moment."
            )
            return

        attachments = attachments_from_results(tool_results)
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

    async def _history(self, scope: str, query: str) -> list[dict]:
        turns: list[Turn] = []
        if self.settings.ai_chat_semantic_memory and self.client.has_key:
            vector = await self.client.embeddings(query)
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
    ) -> tuple[ChatResult, list[str]]:
        tools = TOOL_DEFINITIONS if self.settings.ai_chat_tools and self.client.has_key else None
        results: list[str] = []
        for _ in range(MAX_TOOL_ROUNDS):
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
                output = await execute_tool(
                    str(function.get("name") or ""),
                    arguments,
                    guild=guild,
                    channel=channel,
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
