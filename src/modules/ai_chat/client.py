"""Pollinations chat, embeddings and model catalogue access."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from config import Settings

logger = logging.getLogger(__name__)

FALLBACK_CHAT_URL = "https://text.pollinations.ai/openai"
CATALOG_TTL = 300.0
MAX_MODELS = 6
MODEL_PICKER_LIMIT = 25
RELIABLE_THRESHOLD = 80.0
_PROMPT_KEYS = (
    "promptTextTokens",
    "promptCachedTokens",
    "promptCacheWriteTokens",
    "promptAudioTokens",
    "promptAudioSeconds",
    "promptImageTokens",
    "promptVideoTokens",
)
_COMPLETION_KEYS = (
    "completionTextTokens",
    "completionReasoningTokens",
    "completionAudioTokens",
    "completionAudioSeconds",
    "completionImageTokens",
    "completionVideoSeconds",
    "completionVideoTokens",
)

# Selected models
SELECTED_MODELS=[
    "community/scriptsnsenses-sys/converse-1.3:free",
    "community/Saauf/mistral-large-4",
    "community/Davizigjojo/FreeLLMAPI"
]

@dataclass(slots=True)
class ChatResult:
    content: str = ""
    model: str | None = None
    error: str | None = None
    tool_calls: list[dict] = field(default_factory=list)
    raw_message: dict | None = None


def _priced_total(pricing: dict, keys: tuple[str, ...]) -> float:
    total = 0.0
    for key in keys:
        raw = pricing.get(key)
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > 0:
            total += value
    return total


def is_free(model: dict) -> bool:
    if model.get("agent") or model.get("paid_only"):
        return False
    pricing = model.get("pricing")
    if not isinstance(pricing, dict):
        return False
    if _priced_total(pricing, _PROMPT_KEYS) or _priced_total(pricing, _COMPLETION_KEYS):
        return False
    for adjustment in model.get("pricing_adjustments") or []:
        try:
            if float(adjustment.get("price") or 0) > 0:
                return False
        except (TypeError, ValueError, AttributeError):
            continue
    return True


def is_healthy(model: dict) -> bool:
    health = model.get("health") or {}
    if health.get("status") == "healthy":
        return True
    rate = health.get("success_rate")
    if not isinstance(rate, (int, float)) or isinstance(rate, bool):
        return False
    return rate > RELIABLE_THRESHOLD


def is_chat(model: dict) -> bool:
    endpoints = model.get("supported_endpoints") or []
    return model.get("category") == "text" and "/v1/chat/completions" in endpoints


def select_models(models: list[dict], limit: int = MAX_MODELS) -> list[str]:
    selected = [
        model for model in models if is_free(model) and is_healthy(model) and is_chat(model)
    ]
    selected.sort(
        key=lambda model: (
            not bool(model.get("tools")),
            -((model.get("health") or {}).get("success_rate") or 0),
            -((model.get("health") or {}).get("requests") or 0),
            str(model.get("id")),
        )
    )
    return [str(model["id"]) for model in selected[:limit]]


def parse_facts(content: str) -> list[str]:
    text = (content or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    raw = data.get("facts") if isinstance(data, dict) else data
    if not isinstance(raw, list):
        return []
    facts = []
    for item in raw:
        fact = str(item).strip()
        if 10 <= len(fact) <= 300 and " " in fact:
            facts.append(fact)
    return facts[:3]


class PollinationsClient:
    def __init__(self, settings: Settings, *, session_factory: Any = aiohttp.ClientSession) -> None:
        self.settings = settings
        self._session_factory = session_factory
        self._catalog: list[str] = []
        self._catalog_at = 0.0
        self._catalog_lock = asyncio.Lock()

    @property
    def has_key(self) -> bool:
        return bool(self.settings.pollinations_key_value)

    @property
    def base_url(self) -> str:
        return self.settings.pollinations_api_url.rstrip("/")

    @property
    def chat_url(self) -> str:
        return f"{self.base_url}/chat/completions" if self.has_key else FALLBACK_CHAT_URL

    @property
    def headers(self) -> dict[str, str]:
        key = self.settings.pollinations_key_value
        return {"Authorization": f"Bearer {key}"} if key else {}

    def _timeout(self) -> aiohttp.ClientTimeout:
        return aiohttp.ClientTimeout(total=self.settings.ai_chat_timeout)

    async def catalog(self, *, force: bool = False, limit: int = MAX_MODELS) -> list[str]:
        if not self.has_key:
            return []
        if not force and self._catalog and time.monotonic() - self._catalog_at < CATALOG_TTL:
            return list(self._catalog[:limit])
        async with self._catalog_lock:
            if not force and self._catalog and time.monotonic() - self._catalog_at < CATALOG_TTL:
                return list(self._catalog[:limit])
            started = time.monotonic()
            logger.debug("Pollinations catalogue request")
            try:
                async with (
                    self._session_factory(timeout=self._timeout()) as session,
                    session.get(f"{self.base_url}/models", headers=self.headers) as response,
                ):
                    response.raise_for_status()
                    payload = await response.json()
            except Exception as exc:
                logger.warning("Pollinations model catalogue unavailable: %s", exc)
                return list(self._catalog[:limit])
            models = payload.get("data") if isinstance(payload, dict) else payload
            selected = select_models(
                models if isinstance(models, list) else [], limit=MODEL_PICKER_LIMIT
            )
            if selected:
                self._catalog = selected
                self._catalog_at = time.monotonic()
            logger.debug(
                "Pollinations catalogue loaded: %d model(s) in %.0fms",
                len(selected),
                (time.monotonic() - started) * 1000,
            )
            return list(self._catalog[:limit])

    async def model_for(self, guild_id: int | None, override: str | None = None) -> str:
        if override and override.strip():
            return override.strip()
        
        return SELECTED_MODELS[0]

    async def _models_to_try(self, model: str | None) -> list[str]:
        ordered: list[str] = []

        def add(value: str | None) -> None:
            if value and value not in ordered:
                ordered.append(value)

        add(model)
        for candidate in SELECTED_MODELS:
            add(candidate)
        add(self.settings.pollinations_model)
        add("openai")
        add("openai/gpt-6-luna")
        return ordered

    async def chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        tools: list[dict] | None = None,
    ) -> ChatResult:
        payload_base: dict[str, Any] = {
            "messages": messages,
            "temperature": self.settings.ai_chat_temperature,
            "max_tokens": 1200,
        }
        if tools:
            payload_base["tools"] = tools
            payload_base["tool_choice"] = "auto"

        last_error: str | None = None
        candidates = await self._models_to_try(model)
        logger.debug(
            "Pollinations chat start messages=%d tools=%d candidates=%s",
            len(messages),
            len(tools or []),
            candidates,
        )
        for candidate in candidates:
            started = time.monotonic()
            try:
                async with (
                    self._session_factory(timeout=self._timeout()) as session,
                    session.post(
                        self.chat_url,
                        json={**payload_base, "model": candidate},
                        headers=self.headers,
                    ) as response,
                ):
                    if response.status >= 400:
                        last_error = f"http_{response.status}"
                        logger.warning(
                            "Pollinations model %s failed with HTTP %s",
                            candidate,
                            response.status,
                        )
                        continue
                    payload = await response.json()
            except (TimeoutError, aiohttp.ClientError) as exc:
                last_error = str(exc)
                logger.warning("Pollinations model %s failed: %s", candidate, exc)
                continue
            except Exception as exc:
                last_error = str(exc)
                logger.warning("Pollinations model %s failed: %s", candidate, exc)
                continue

            try:
                choice = payload["choices"][0]["message"]
            except (KeyError, IndexError, TypeError):
                last_error = "invalid_response"
                continue
            content = str(choice.get("content") or "").strip()
            tool_calls = choice.get("tool_calls") or []
            if content or tool_calls:
                logger.info(
                    "Pollinations chat ok model=%s duration=%.0fms chars=%d tool_calls=%d",
                    candidate,
                    (time.monotonic() - started) * 1000,
                    len(content),
                    len(tool_calls),
                )
                return ChatResult(
                    content=content,
                    model=candidate,
                    tool_calls=tool_calls,
                    raw_message=choice,
                )
            last_error = "empty_response"
        logger.warning(
            "Pollinations chat failed after %d model(s): %s", len(candidates), last_error
        )
        return ChatResult(error=last_error or "all_failed")

    async def stream_chat(
        self,
        messages: list[dict],
        *,
        model: str | None = None,
        tools: list[dict] | None = None,
        on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> ChatResult:
        payload_base: dict[str, Any] = {
            "messages": messages,
            "temperature": self.settings.ai_chat_temperature,
            "max_tokens": 1200,
            "stream": True,
        }
        if tools:
            payload_base["tools"] = tools
            payload_base["tool_choice"] = "auto"

        last_error: str | None = None
        candidates = await self._models_to_try(model)
        logger.debug(
            "Pollinations stream start messages=%d tools=%d candidates=%s",
            len(messages),
            len(tools or []),
            candidates,
        )
        for candidate in candidates:
            started = time.monotonic()
            try:
                async with (
                    self._session_factory(timeout=self._timeout()) as session,
                    session.post(
                        self.chat_url,
                        json={**payload_base, "model": candidate},
                        headers=self.headers,
                    ) as response,
                ):
                    if response.status >= 400:
                        last_error = f"http_{response.status}"
                        logger.warning(
                            "Pollinations stream %s failed with HTTP %s",
                            candidate,
                            response.status,
                        )
                        continue
                    content, tool_calls = await self._consume_stream(response, on_delta)
            except (TimeoutError, aiohttp.ClientError) as exc:
                last_error = str(exc)
                logger.warning("Pollinations stream %s failed: %s", candidate, exc)
                continue
            except Exception as exc:
                last_error = str(exc)
                logger.warning("Pollinations stream %s failed: %s", candidate, exc)
                continue

            if content or tool_calls:
                logger.info(
                    "Pollinations stream ok model=%s duration=%.0fms chars=%d tool_calls=%d",
                    candidate,
                    (time.monotonic() - started) * 1000,
                    len(content),
                    len(tool_calls),
                )
                raw_message: dict[str, Any] = {"role": "assistant", "content": content}
                if tool_calls:
                    raw_message["tool_calls"] = tool_calls
                return ChatResult(
                    content=content,
                    model=candidate,
                    tool_calls=tool_calls,
                    raw_message=raw_message,
                )
            last_error = "empty_stream"

        logger.warning(
            "Streaming unavailable after %d model(s) (%s); falling back to a normal request",
            len(candidates),
            last_error,
        )
        return await self.chat(messages, model=model, tools=tools)

    async def _consume_stream(
        self,
        response: Any,
        on_delta: Callable[[str], Awaitable[None]] | None,
    ) -> tuple[str, list[dict]]:
        parts: list[str] = []
        tool_calls: dict[int, dict] = {}
        async for raw_line in response.content:
            line = raw_line.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = payload.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            text = delta.get("content") or ""
            if isinstance(text, str) and text:
                parts.append(text)
                if on_delta is not None:
                    await on_delta(text)
            for raw_call in delta.get("tool_calls") or []:
                index = int(raw_call.get("index") or 0)
                entry = tool_calls.setdefault(
                    index,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                if raw_call.get("id"):
                    entry["id"] = str(raw_call["id"])
                if raw_call.get("type"):
                    entry["type"] = str(raw_call["type"])
                function = raw_call.get("function") or {}
                if function.get("name"):
                    entry["function"]["name"] = str(function["name"])
                if function.get("arguments"):
                    entry["function"]["arguments"] += str(function["arguments"])
        return "".join(parts), [tool_calls[index] for index in sorted(tool_calls)]

    async def embeddings(self, text: str, *, model: str | None = None) -> list[float] | None:
        if not self.has_key or not text.strip():
            return None
        model = model or self.settings.pollinations_embedding_model
        started = time.monotonic()
        logger.debug("Pollinations embeddings start model=%s chars=%d", model, len(text))
        try:
            async with (
                self._session_factory(timeout=self._timeout()) as session,
                session.post(
                    f"{self.base_url}/embeddings",
                    json={"model": model, "input": text},
                    headers=self.headers,
                ) as response,
            ):
                response.raise_for_status()
                payload = await response.json()
            vector = payload["data"][0]["embedding"]
            if not isinstance(vector, list):
                logger.warning("Pollinations embeddings returned no vector")
                return None
            logger.debug(
                "Pollinations embeddings ok model=%s dimensions=%d duration=%.0fms",
                model,
                len(vector),
                (time.monotonic() - started) * 1000,
            )
            return [float(value) for value in vector]
        except Exception as exc:
            logger.warning("Pollinations embeddings failed: %s", exc)
            return None

    async def json_completion(
        self, messages: list[dict], *, model: str | None = None
    ) -> str | None:
        result = await self.chat(messages, model=model)
        return result.content if not result.error else None
