"""Lifecycle for the monitoring dashboard and its stats source."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
from typing import TYPE_CHECKING

from aiohttp import web

from modules.monitor.collector import MonitorAuthError, PanelClient, PanelCollector
from modules.monitor.local_source import LocalCollector
from modules.monitor.store import HistoryStore
from modules.monitor.web import create_app

if TYPE_CHECKING:
    from config import Settings

logger = logging.getLogger(__name__)


class MonitorService:
    """Serve the dashboard and feed it from the best available source."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.store = HistoryStore(maxlen=settings.monitor_history)
        self.port = settings.monitor_port or int(os.environ.get("SERVER_PORT") or 6624)
        self._stop = asyncio.Event()
        self._runner: web.AppRunner | None = None
        self._collector: asyncio.Task[None] | None = None

    @property
    def enabled(self) -> bool:
        return self.settings.monitor_enabled

    def public_url(self) -> str | None:
        if self.settings.monitor_public_url:
            return self.settings.monitor_public_url
        host = os.environ.get("SERVER_IP", "")
        if not host or host in ("0.0.0.0", "::", "127.0.0.1"):
            return None
        with contextlib.suppress(OSError):
            host = socket.gethostbyaddr(host)[0]
        return f"http://{host}:{self.port}"

    async def start(self) -> None:
        if not self.enabled:
            logger.info("Monitor disabled (MONITOR_ENABLED=false)")
            return
        app = create_app(self.store, self.settings)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self.settings.monitor_host, self.port)
        try:
            await site.start()
        except OSError as exc:
            logger.error(
                "Monitor dashboard cannot bind %s:%d: %s",
                self.settings.monitor_host,
                self.port,
                exc,
            )
            await runner.cleanup()
            return

        self._runner = runner
        logger.info(
            "Monitor dashboard on http://%s:%d (%s)",
            self.settings.monitor_host,
            self.port,
            self.public_url() or "allocation du panel",
        )
        self._collector = asyncio.create_task(self._collect(), name="monitor-collector")
        try:
            await self._stop.wait()
        finally:
            await self._shutdown()

    async def _collect(self) -> None:
        key = self.settings.sillydev_key_value
        server = self.settings.sillydev_server
        if key and server:
            logger.info("Monitor source: SillyDev panel websocket (%s)", server)
            client = PanelClient(self.settings.sillydev_panel_url, key, server)
            try:
                await PanelCollector(client, self.store, self.settings.monitor_interval).run()
            except MonitorAuthError as exc:
                logger.error("Panel monitor unavailable (%s); falling back to local metrics", exc)
                self.store.set_error(str(exc))
                await LocalCollector(self.store).run()
        else:
            logger.info(
                "Monitor source: local metrics "
                "(set SILLYDEV_API_KEY and SILLYDEV_SERVER for panel stats)"
            )
            await LocalCollector(self.store).run()

    async def _shutdown(self) -> None:
        if self._collector is not None:
            self._collector.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._collector
            self._collector = None
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    async def stop(self) -> None:
        self._stop.set()
