"""Web search tools backed by Tavily or Brave."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

MAX_RESULTS = 5
TIMEOUT = aiohttp.ClientTimeout(total=15)


def _normalise(items: list[dict[str, Any]], limit: int) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    for item in items[:limit]:
        results.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("content") or item.get("description") or ""),
            }
        )
    return results


async def _tavily(
    query: str, limit: int, api_key: str, session_factory: Any
) -> list[dict[str, str]]:
    async with (
        session_factory(timeout=TIMEOUT) as session,
        session.post(
            "https://api.tavily.com/search",
            json={"api_key": api_key, "query": query, "max_results": limit},
        ) as response,
    ):
        response.raise_for_status()
        payload = await response.json()
    return _normalise(payload.get("results") or [], limit)


async def _brave(
    query: str, limit: int, api_key: str, session_factory: Any
) -> list[dict[str, str]]:
    async with (
        session_factory(timeout=TIMEOUT) as session,
        session.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": limit},
            headers={"Accept": "application/json", "X-Subscription-Token": api_key},
        ) as response,
    ):
        response.raise_for_status()
        payload = await response.json()
    return _normalise((payload.get("web") or {}).get("results") or [], limit)


async def web_search(
    query: str,
    limit: int = 5,
    *,
    tavily_key: str | None = None,
    brave_key: str | None = None,
    session_factory: Any = aiohttp.ClientSession,
) -> str:
    query = query.strip()
    if not query:
        return json.dumps({"error": "empty query"})
    limit = max(1, min(int(limit), MAX_RESULTS))
    try:
        if tavily_key:
            results = await _tavily(query, limit, tavily_key, session_factory)
        elif brave_key:
            results = await _brave(query, limit, brave_key, session_factory)
        else:
            return json.dumps(
                {"error": "No web search key configured (TAVILY_API_KEY or BRAVE_SEARCH_API_KEY)"}
            )
    except Exception as exc:
        return json.dumps({"error": f"web search failed: {exc}"})
    return json.dumps({"query": query, "results": results}, ensure_ascii=False)
