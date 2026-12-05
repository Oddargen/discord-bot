"""SillyDev panel websocket collector.

The panel exposes short-lived console websocket credentials on
``GET /servers/{server}/websocket``.  Once authenticated the node streams
``stats`` events describing the server's CPU, memory, disk and network use.
This module keeps a small reconnecting client around that endpoint.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import aiohttp

if TYPE_CHECKING:
    from modules.monitor.store import HistoryStore

logger = logging.getLogger(__name__)

ORIGIN = "https://sillydev.co.uk"


class MonitorError(RuntimeError):
    """Base error for the monitoring subsystem."""


class MonitorAuthError(MonitorError):
    """The panel refused the API key (permanent until the key changes)."""


class MonitorRejected(MonitorError):
    """A websocket token was rejected; reconnect to get a fresh one."""


class MonitorSuspended(MonitorError):
    """The server is suspended; the node closes the socket with 4409."""


class MonitorBooting(MonitorError):
    """The node is still loading the server; close code 4410."""


class RateLimited(MonitorError):
    """The panel asked us to wait before calling again."""

    def __init__(self, retry_after: float) -> None:
        super().__init__(f"rate limited for {retry_after:.0f}s")
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True)
class Sample:
    """One resource measurement."""

    ts: float
    state: str
    cpu: float
    memory: int
    memory_limit: int
    disk: int
    net_rx: int
    net_tx: int
    uptime_ms: int

    def to_dict(self, previous: Sample | None = None) -> dict[str, Any]:
        dt = self.ts - previous.ts if previous is not None else 0.0
        rx_rate = tx_rate = 0.0
        if previous is not None and dt > 0:
            rx_rate = max(0.0, (self.net_rx - previous.net_rx) / dt)
            tx_rate = max(0.0, (self.net_tx - previous.net_tx) / dt)
        return {
            "ts": round(self.ts, 3),
            "state": self.state,
            "cpu": round(max(0.0, self.cpu), 2),
            "memory": max(0, self.memory),
            "memory_limit": max(0, self.memory_limit),
            "disk": max(0, self.disk),
            "rx": max(0, self.net_rx),
            "tx": max(0, self.net_tx),
            "rx_rate": round(rx_rate, 1),
            "tx_rate": round(tx_rate, 1),
            "uptime": max(0, self.uptime_ms),
        }


def parse_stats(payload: str | bytes | bytearray | dict[str, Any]) -> Sample | None:
    """Turn a ``stats`` event payload into a :class:`Sample`."""
    if isinstance(payload, (str, bytes, bytearray)):
        try:
            data: Any = json.loads(payload)
        except (TypeError, ValueError):
            logger.debug("Ignoring a malformed stats payload")
            return None
    else:
        data = payload
    if not isinstance(data, dict):
        return None
    network = data.get("network")
    if not isinstance(network, dict):
        network = {}

    def _int(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def _float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    return Sample(
        ts=time.time(),
        state=str(data.get("state") or "unknown"),
        cpu=_float(data.get("cpu_absolute")),
        memory=_int(data.get("memory_bytes")),
        memory_limit=_int(data.get("memory_limit_bytes")),
        disk=_int(data.get("disk_bytes")),
        net_rx=_int(network.get("rx_bytes")),
        net_tx=_int(network.get("tx_bytes")),
        uptime_ms=_int(data.get("uptime")),
    )


@dataclass(frozen=True, slots=True)
class ConsoleCredentials:
    token: str
    socket: str
    sessions: str


class PanelClient:
    """Minimal client for the panel's console websocket endpoint."""

    def __init__(self, base_url: str, api_key: str, server: str) -> None:
        self._base = base_url.rstrip("/")
        self._api_key = api_key
        self._server = server

    async def credentials(self, session: aiohttp.ClientSession) -> ConsoleCredentials:
        url = f"{self._base}/servers/{self._server}/websocket"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
        async with session.get(url, headers=headers) as response:
            if response.status in (401, 403):
                raise MonitorAuthError(f"the panel rejected the API key (HTTP {response.status})")
            if response.status == 429:
                raise RateLimited(_retry_after(response.headers, 5.0))
            if response.status >= 400:
                raise MonitorError(f"websocket credentials failed (HTTP {response.status})")
            payload = await response.json(content_type=None)
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise MonitorError("websocket credentials response has no data")
        token = data.get("token")
        socket = data.get("socket")
        if not token or not socket:
            raise MonitorError("websocket credentials are incomplete")
        return ConsoleCredentials(
            token=str(token),
            socket=str(socket),
            sessions=str(data.get("sessions") or ""),
        )


def _retry_after(headers: Any, default: float) -> float:
    with contextlib.suppress(TypeError, ValueError):
        return max(0.5, float(headers.get("Retry-After", default)))
    return default


def _event(message: str) -> dict[str, Any]:
    try:
        data = json.loads(message)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class PanelCollector:
    """Keep a console websocket open and append every ``stats`` payload."""

    def __init__(self, client: PanelClient, store: HistoryStore, interval: float = 5.0) -> None:
        self._client = client
        self._store = store
        self._interval = max(1.0, interval)

    async def run(self) -> None:
        backoff = 1.0
        while True:
            try:
                await self._connect()
                backoff = 1.0
                await asyncio.sleep(1.0)
            except asyncio.CancelledError:
                raise
            except MonitorAuthError:
                raise
            except MonitorSuspended:
                logger.warning("Server suspended; pausing the panel monitor for 5 minutes")
                await asyncio.sleep(300)
            except MonitorBooting:
                await asyncio.sleep(5)
            except RateLimited as exc:
                await asyncio.sleep(exc.retry_after)
            except Exception as exc:
                logger.warning("Panel monitor disconnected: %s; retry in %.0fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    async def _connect(self) -> None:
        logger.debug("Connecting to the SillyDev panel websocket")
        async with aiohttp.ClientSession() as session:
            credentials = await self._client.credentials(session)
            async with session.ws_connect(
                credentials.socket,
                headers={"Origin": ORIGIN},
                heartbeat=30,
                max_msg_size=1 << 20,
            ) as ws:
                await ws.send_json({"event": "auth", "args": [credentials.token]})
                await self._await_auth(ws)
                logger.info("Panel websocket authenticated")
                self._store.set_source("SillyDev panel websocket")
                code = await self._pump(ws, session)
                logger.debug("Panel websocket closed with code %s", code)
                if code == 4409:
                    raise MonitorSuspended()
                if code == 4410:
                    raise MonitorBooting()

    async def _await_auth(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 15
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise MonitorError("websocket authentication timed out")
            message = await asyncio.wait_for(ws.receive(), timeout=remaining)
            if message.type is not aiohttp.WSMsgType.TEXT:
                raise MonitorError(f"websocket closed during authentication ({message.type.name})")
            name = _event(message.data).get("event")
            if name == "auth success":
                return
            if name in ("jwt error", "token expired"):
                raise MonitorRejected("the websocket token was rejected")

    async def _pump(
        self, ws: aiohttp.ClientWebSocketResponse, session: aiohttp.ClientSession
    ) -> int | None:
        loop = asyncio.get_running_loop()
        last_poll = 0.0
        while True:
            if loop.time() - last_poll >= self._interval:
                await ws.send_json({"event": "send stats"})
                last_poll = loop.time()
            wait = max(0.5, self._interval - (loop.time() - last_poll))
            try:
                message = await asyncio.wait_for(ws.receive(), timeout=wait)
            except TimeoutError:
                continue
            if message.type is aiohttp.WSMsgType.TEXT:
                await self._handle(message.data, ws, session)
            elif message.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.ERROR,
            ):
                return ws.close_code

    async def _handle(
        self,
        raw: str,
        ws: aiohttp.ClientWebSocketResponse,
        session: aiohttp.ClientSession,
    ) -> None:
        event = _event(raw)
        name = event.get("event")
        args = event.get("args") or []
        if name == "stats":
            if args:
                sample = parse_stats(args[0])
                if sample is not None:
                    await self._store.append(sample)
        elif name in ("token expiring", "token expired"):
            credentials = await self._client.credentials(session)
            await ws.send_json({"event": "auth", "args": [credentials.token]})
        elif name == "jwt error":
            raise MonitorRejected("the websocket token was rejected")
        elif name == "status":
            self._store.set_state(str(args[0]) if args else "unknown")
        elif name == "daemon error":
            logger.warning("Panel node error: %s", args[0] if args else "unknown")
        elif name == "throttled":
            logger.debug("Panel throttled event: %s", args[0] if args else "unknown")
