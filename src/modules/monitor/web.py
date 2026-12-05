"""HTTP dashboard, JSON history and SSE stream for the monitor."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web

if TYPE_CHECKING:
    from config import Settings
    from modules.monitor.store import HistoryStore

logger = logging.getLogger(__name__)

DASHBOARD = Path(__file__).with_name("dashboard.html")


def _sse(event: str, data: Any) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode()


def _snapshot(store: HistoryStore, settings: Settings) -> dict[str, Any]:
    data = store.snapshot()
    data["cpu_limit"] = settings.monitor_cpu_limit
    return data


def _auth_middleware(settings: Settings) -> Any:
    expected = settings.monitor_token_value

    @web.middleware
    async def middleware(request: web.Request, handler: Any) -> web.StreamResponse:
        if expected and request.path != "/healthz":
            supplied = request.query.get("token") or request.headers.get("X-Monitor-Token")
            if supplied != expected:
                logger.warning(
                    "Monitor request rejected path=%s remote=%s",
                    request.path,
                    request.remote,
                )
                return web.Response(status=401, text="Unauthorized")
        return await handler(request)

    return middleware


def create_app(store: HistoryStore, settings: Settings) -> web.Application:
    async def index(request: web.Request) -> web.Response:
        html = DASHBOARD.read_text(encoding="utf-8")
        return web.Response(
            text=html,
            content_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    async def history(request: web.Request) -> web.Response:
        return web.json_response(_snapshot(store, settings))

    async def health(request: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def stream(request: web.Request) -> web.StreamResponse:
        response = web.StreamResponse(
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            }
        )
        await response.prepare(request)
        queue = store.subscribe()
        try:
            await response.write(_sse("snapshot", _snapshot(store, settings)))
            while True:
                try:
                    event, data = await asyncio.wait_for(queue.get(), timeout=15)
                except TimeoutError:
                    await response.write(b": ping\n\n")
                    continue
                await response.write(_sse(event, data))
        except ConnectionResetError:
            pass
        finally:
            store.unsubscribe(queue)
        return response

    app = web.Application(middlewares=[_auth_middleware(settings)])
    app.router.add_get("/", index)
    app.router.add_get("/api/history", history)
    app.router.add_get("/api/stream", stream)
    app.router.add_get("/healthz", health)
    return app
