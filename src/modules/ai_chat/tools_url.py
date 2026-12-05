"""Read a public web page with SSRF protections."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=15)
MAX_BYTES = 250_000
MAX_REDIRECTS = 3


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.skip:
            self.skip -= 1

    def handle_data(self, data: str) -> None:
        if not self.skip and data.strip():
            self.parts.append(" ".join(data.split()))


def _public_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return not (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


async def _validate_url(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        return "Only http and https URLs are allowed."
    if not parts.hostname or parts.username or parts.password:
        return "Invalid URL."
    host = parts.hostname
    if host.casefold() in {"localhost", "localhost.localdomain"} or host.casefold().endswith(
        ".local"
    ):
        return "Local addresses are not allowed."
    try:
        ipaddress.ip_address(host)
        if not _public_ip(host):
            return "Private addresses are not allowed."
        return None
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None)
    except OSError:
        return "Could not resolve the host."
    if not infos or any(not _public_ip(info[4][0]) for info in infos):
        return "Private addresses are not allowed."
    return None


async def read_url(
    url: str,
    max_chars: int = 4000,
    *,
    session_factory: Any = aiohttp.ClientSession,
) -> str:
    url = url.strip()
    if not url:
        return json.dumps({"error": "empty URL"})
    max_chars = max(200, min(int(max_chars), 8000))
    current = url
    try:
        async with session_factory(timeout=TIMEOUT) as session:
            for _ in range(MAX_REDIRECTS + 1):
                error = await _validate_url(current)
                if error:
                    return json.dumps({"error": error})
                async with session.get(
                    current,
                    allow_redirects=False,
                    headers={
                        "User-Agent": "Oddargen/1.0 (+https://github.com/Oddargen/discord-bot)"
                    },
                ) as response:
                    if response.status in {301, 302, 303, 307, 308}:
                        location = response.headers.get("Location")
                        if not location:
                            return json.dumps({"error": "Redirect without a Location header."})
                        current = urljoin(current, location)
                        continue
                    if response.status >= 400:
                        return json.dumps({"error": f"HTTP {response.status} for {current}"})
                    content_type = (response.headers.get("Content-Type") or "").casefold()
                    if content_type and not any(
                        item in content_type
                        for item in (
                            "text/",
                            "application/json",
                            "application/xml",
                            "application/xhtml",
                        )
                    ):
                        return json.dumps({"error": f"Unsupported content type: {content_type}"})
                    raw = await response.content.read(MAX_BYTES + 1)
                    break
            else:
                return json.dumps({"error": "Too many redirects."})
    except Exception as exc:
        return json.dumps({"error": f"read_url failed: {exc}"})

    charset = "utf-8"
    if "charset=" in content_type:
        charset = content_type.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
    try:
        text = raw.decode(charset, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    title = ""
    if "html" in content_type:
        match = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
        title = " ".join(match.group(1).split()) if match else ""
        extractor = _TextExtractor()
        try:
            extractor.feed(text)
            text = " ".join(extractor.parts)
        except Exception:
            text = " ".join(text.split())
    else:
        text = " ".join(text.split())
    return json.dumps(
        {
            "url": current,
            "title": title,
            "text": text[:max_chars],
            "truncated": len(text) > max_chars or len(raw) > MAX_BYTES,
        },
        ensure_ascii=False,
    )
