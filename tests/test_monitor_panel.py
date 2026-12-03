"""The panel websocket client against a fake console endpoint."""

from __future__ import annotations

import asyncio
import contextlib
import json

from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestServer

from modules.monitor.collector import (
    ConsoleCredentials,
    PanelClient,
    PanelCollector,
    parse_stats,
)
from modules.monitor.store import HistoryStore

STATS = {
    "state": "running",
    "cpu_absolute": 7.5,
    "memory_bytes": 64 * 1048576,
    "memory_limit_bytes": 256 * 1048576,
    "disk_bytes": 50 * 1048576,
    "network": {"rx_bytes": 1000, "tx_bytes": 2000},
    "uptime": 90000,
}


async def test_panel_collector_end_to_end() -> None:
    async def credentials(request: web.Request) -> web.Response:
        return web.json_response(
            {
                "data": {
                    "token": "tok",
                    "socket": str(request.url.with_scheme("ws").with_path("/ws")),
                    "sessions": "",
                }
            }
        )

    async def websocket(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        auth = await ws.receive_json()
        assert auth == {"event": "auth", "args": ["tok"]}
        await ws.send_json({"event": "auth success"})
        polls = 0
        async for message in ws:
            if message.type is not WSMsgType.TEXT:
                continue
            event = json.loads(message.data)
            if event.get("event") == "send stats":
                polls += 1
                await ws.send_json({"event": "stats", "args": [json.dumps(STATS)]})
                if polls == 1:
                    await ws.send_json({"event": "token expiring"})
            elif event.get("event") == "auth":
                await ws.send_json({"event": "auth success"})
        return ws

    app = web.Application()
    app.router.add_get("/servers/srv/websocket", credentials)
    app.router.add_get("/ws", websocket)
    server = TestServer(app)
    await server.start_server()
    try:
        base = str(server.make_url("/")).rstrip("/")
        store = HistoryStore()
        collector = PanelCollector(PanelClient(base, "key", "srv"), store, interval=1.0)
        task = asyncio.create_task(collector.run())
        try:
            for _ in range(60):
                await asyncio.sleep(0.1)
                if len(store.snapshot()["samples"]) >= 2:
                    break
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        snapshot = store.snapshot()
        assert len(snapshot["samples"]) >= 2
        assert snapshot["source"] == "SillyDev panel websocket"
        assert snapshot["samples"][0]["memory"] == 64 * 1048576
    finally:
        await server.close()


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict[str, object]] = []

    async def send_json(self, data: dict[str, object]) -> None:
        self.sent.append(data)


class FakeClient:
    async def credentials(self, session: object) -> ConsoleCredentials:
        return ConsoleCredentials(token="fresh", socket="ws://example/ws", sessions="")


async def test_handle_stats_and_status() -> None:
    store = HistoryStore()
    collector = PanelCollector(FakeClient(), store)  # type: ignore[arg-type]
    ws = FakeWebSocket()
    await collector._handle(
        json.dumps({"event": "status", "args": ["stopping"]}),
        ws,
        None,  # type: ignore[arg-type]
    )
    assert store.state == "stopping"
    await collector._handle(
        json.dumps({"event": "stats", "args": [json.dumps(STATS)]}),
        ws,
        None,  # type: ignore[arg-type]
    )
    assert len(store.snapshot()["samples"]) == 1


async def test_handle_token_expiring_refreshes() -> None:
    store = HistoryStore()
    collector = PanelCollector(FakeClient(), store)  # type: ignore[arg-type]
    ws = FakeWebSocket()
    await collector._handle(
        json.dumps({"event": "token expiring"}),
        ws,
        None,  # type: ignore[arg-type]
    )
    assert ws.sent == [{"event": "auth", "args": ["fresh"]}]


def test_parse_stats_fills_defaults() -> None:
    sample = parse_stats({"state": "running"})
    assert sample is not None
    assert sample.cpu == 0.0
    assert sample.memory == 0
    assert sample.memory_limit == 0
