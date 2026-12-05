"""Wikipedia summary and search tool."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=15)
HEADERS = {"User-Agent": "Oddargen/1.0 (+https://github.com/Oddargen/discord-bot)"}


def _language(value: str) -> str:
    value = value.strip().lower()
    return value if re.fullmatch(r"[a-z]{2,3}", value) else "fr"


async def wikipedia(
    query: str,
    language: str = "fr",
    *,
    session_factory: Any = aiohttp.ClientSession,
) -> str:
    query = query.strip()
    if not query:
        return json.dumps({"error": "empty query"})
    language = _language(language)
    try:
        async with session_factory(timeout=TIMEOUT) as session:
            summary_url = (
                f"https://{language}.wikipedia.org/api/rest_v1/page/summary/"
                f"{quote(query.replace(' ', '_'), safe='')}"
            )
            async with session.get(summary_url, headers=HEADERS) as response:
                if response.status == 200:
                    payload = await response.json()
                    extract = str(payload.get("extract") or "").strip()
                    if extract:
                        return json.dumps(
                            {
                                "title": payload.get("title") or query,
                                "extract": extract,
                                "url": (payload.get("content_urls") or {})
                                .get("desktop", {})
                                .get("page", ""),
                                "language": language,
                            },
                            ensure_ascii=False,
                        )
            async with session.get(
                f"https://{language}.wikipedia.org/w/api.php",
                headers=HEADERS,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": 3,
                    "format": "json",
                    "utf8": 1,
                },
            ) as response:
                response.raise_for_status()
                payload = await response.json()
    except Exception as exc:
        return json.dumps({"error": f"wikipedia lookup failed: {exc}"})

    results = []
    for item in (payload.get("query") or {}).get("search") or []:
        title = str(item.get("title") or "")
        results.append(
            {
                "title": title,
                "snippet": re.sub(r"<[^>]+>", "", str(item.get("snippet") or "")),
                "url": f"https://{language}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
            }
        )
    return json.dumps(
        {"query": query, "language": language, "results": results},
        ensure_ascii=False,
    )
