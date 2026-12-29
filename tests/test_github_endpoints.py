"""The ``secret:@:port`` format and the listeners built from it."""

from __future__ import annotations

import hashlib
import hmac
import json
import socket

import aiohttp
import pytest

from modules.github.endpoints import WebhookEndpoint, mask_entry, parse_endpoints
from modules.github.webhook import WEBHOOK_PATH, WebhookListeners


def test_empty_value_means_no_endpoint() -> None:
    assert parse_endpoints("") == []
    assert parse_endpoints("   ") == []
    assert parse_endpoints(None) == []


def test_single_entry() -> None:
    assert parse_endpoints("s3cret:@:8080") == [WebhookEndpoint("s3cret", 8080)]


def test_several_entries_and_separators() -> None:
    expected = [WebhookEndpoint("a", 8080), WebhookEndpoint("b", 8081), WebhookEndpoint("c", 8082)]
    assert parse_endpoints("a:@:8080, b:@:8081;c:@:8082") == expected


def test_secret_may_contain_the_separator() -> None:
    assert parse_endpoints("a:@:b:@:9000") == [WebhookEndpoint("a:@:b", 9000)]


def test_trailing_comma_is_ignored() -> None:
    assert parse_endpoints("a:@:8080,") == [WebhookEndpoint("a", 8080)]


def test_missing_port_is_rejected() -> None:
    with pytest.raises(ValueError, match="must end with"):
        parse_endpoints("s3cret")


def test_missing_secret_is_rejected() -> None:
    with pytest.raises(ValueError, match="no secret"):
        parse_endpoints(":@:8080")


def test_non_numeric_port_is_rejected() -> None:
    with pytest.raises(ValueError, match="no numeric port"):
        parse_endpoints("s3cret:@:http")


@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_port_range_is_enforced(port: str) -> None:
    with pytest.raises(ValueError):
        parse_endpoints(f"s3cret:@:{port}")


def test_duplicate_port_is_rejected() -> None:
    with pytest.raises(ValueError, match="declared twice"):
        parse_endpoints("a:@:8080,b:@:8080")


def test_errors_never_echo_the_secret() -> None:
    assert mask_entry("sup3r-s3cret:@:http") == "***:@:http"
    assert mask_entry("no-separator") == "***"
    with pytest.raises(ValueError) as excinfo:
        parse_endpoints("sup3r-s3cret:@:http")
    assert "sup3r-s3cret" not in str(excinfo.value)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def post(session: aiohttp.ClientSession, port: int, secret: str) -> int:
    body = json.dumps({"action": "published", "repository": {"full_name": "o/r"}}).encode()
    headers = {
        "X-GitHub-Event": "release",
        "X-GitHub-Delivery": "d1",
        "X-Hub-Signature-256": sign(secret, body),
        "Content-Type": "application/json",
    }
    url = f"http://127.0.0.1:{port}{WEBHOOK_PATH}"
    async with session.post(url, data=body, headers=headers) as response:
        return response.status


async def test_listeners_are_off_without_endpoints() -> None:
    async def handler(event: str, delivery: str, payload: dict) -> int:
        return 0

    listeners = WebhookListeners([], handler)
    assert not listeners.enabled
    assert listeners.urls == []
    assert await listeners.start() == 0


async def test_each_port_keeps_its_own_secret() -> None:
    port_a, port_b = free_port(), free_port()
    seen: list[str] = []

    async def handler(event: str, delivery: str, payload: dict) -> int:
        seen.append(event)
        return 1

    listeners = WebhookListeners(
        [WebhookEndpoint("alpha", port_a), WebhookEndpoint("beta", port_b)],
        handler,
        host="127.0.0.1",
    )
    assert await listeners.start() == 2
    try:
        assert listeners.urls == [
            f"http://127.0.0.1:{port_a}{WEBHOOK_PATH}",
            f"http://127.0.0.1:{port_b}{WEBHOOK_PATH}",
        ]
        async with aiohttp.ClientSession() as session:
            assert await post(session, port_a, "alpha") == 202
            assert await post(session, port_a, "beta") == 401
            assert await post(session, port_b, "beta") == 202
            assert await post(session, port_b, "alpha") == 401
    finally:
        await listeners.stop()
    assert seen == ["release", "release"]


async def test_one_busy_port_does_not_stop_the_others() -> None:
    busy, free = free_port(), free_port()
    occupied = socket.socket()
    occupied.bind(("127.0.0.1", busy))
    occupied.listen(1)

    async def handler(event: str, delivery: str, payload: dict) -> int:
        return 1

    listeners = WebhookListeners(
        [WebhookEndpoint("alpha", busy), WebhookEndpoint("beta", free)],
        handler,
        host="127.0.0.1",
    )
    try:
        assert await listeners.start() == 1
        async with aiohttp.ClientSession() as session:
            assert await post(session, free, "beta") == 202
    finally:
        await listeners.stop()
        occupied.close()
