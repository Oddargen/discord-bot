"""Logging setup shared by the bot and its modules."""

from __future__ import annotations

import contextlib
import json
import logging
import queue
import re
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib import error, request

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

logger = logging.getLogger(__name__)

_WEBHOOK_URL_RE = re.compile(
    r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+(?:[?#].*)?"
)
_REDACT_RE = re.compile(r"https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+")
_LEVEL_COLORS = {
    logging.CRITICAL: 0xED4245,
    logging.ERROR: 0xED4245,
    logging.WARNING: 0xFEE75C,
    logging.INFO: 0x48E70D,
    logging.DEBUG: 0x99AAB5,
}

GLOBAL_SETTINGS_GUILD_ID = 0
CONSOLE_WEBHOOK_KEY = "console_webhook_url"

_webhook_handler: DiscordWebhookHandler | None = None


def validate_webhook_url(url: str) -> bool:
    """Return whether ``url`` looks like a Discord webhook URL."""
    return bool(_WEBHOOK_URL_RE.fullmatch(url.strip()))


def mask_webhook_url(url: str) -> str:
    """Show the webhook id without exposing its token."""
    match = re.match(
        r"(https://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/\d+)/[\w-]+",
        url,
    )
    return f"{match.group(1)}/…" if match else "configured webhook"


def _redact(text: str) -> str:
    return _REDACT_RE.sub("https://discord.com/api/webhooks/<redacted>", text)


def _retry_after(exc: error.HTTPError) -> float:
    try:
        payload = json.loads(exc.read().decode("utf-8"))
        return float(payload.get("retry_after", 1))
    except (ValueError, OSError):
        try:
            return float(exc.headers.get("Retry-After", "1"))
        except (TypeError, ValueError):
            return 1.0


class DiscordWebhookHandler(logging.Handler):
    """Send log records to a Discord webhook without blocking the event loop."""

    def __init__(
        self,
        url: str,
        *,
        level: int = logging.NOTSET,
        transport: Callable[[dict[str, Any]], None] | None = None,
        batch_size: int = 8,
        flush_interval: float = 2.0,
        timeout: float = 5.0,
    ) -> None:
        super().__init__(level)
        if not validate_webhook_url(url):
            raise ValueError("Invalid Discord webhook URL")
        self.url = url
        self.batch_size = max(1, batch_size)
        self.flush_interval = max(0.0, flush_interval)
        self.timeout = timeout
        self._transport = transport or self._post
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=250)
        self._stopping = False
        self.dropped = 0
        self._thread = threading.Thread(
            target=self._worker, name="discord-log-webhook", daemon=True
        )
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._queue.put_nowait(self._payload(record))
        except queue.Full:
            self.dropped += 1
        except Exception:
            self.handleError(record)

    def _payload(self, record: logging.LogRecord) -> dict[str, Any]:
        message = record.getMessage()
        if record.exc_info:
            exception = self.formatException(record.exc_info)
            message = f"{message}\n{exception}" if message else exception
        message = _redact(message).replace("```", "`\u200b``")
        if len(message) > 3500:
            message = message[:3499] + "…"
        level = record.levelname
        description = f"**{level}** · `{record.name}`\n```\n{message or '(no message)'}\n```"
        return {
            "embeds": [
                {
                    "title": f"{level} · {record.name}"[:256],
                    "description": description[:4096],
                    "color": _LEVEL_COLORS.get(record.levelno, 0x48E70D),
                    "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                    "footer": {"text": f"{record.filename}:{record.lineno}"[:2048]},
                }
            ],
            "allowed_mentions": {"parse": []},
        }

    def _worker(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            batch = [item]
            deadline = time.monotonic() + self.flush_interval
            while len(batch) < self.batch_size:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    item = self._queue.get(timeout=remaining)
                except queue.Empty:
                    break
                if item is None:
                    self._stopping = True
                    break
                batch.append(item)
            self._send(batch)
            if self._stopping:
                return

    def _send(self, batch: list[dict[str, Any]]) -> None:
        embeds: list[dict[str, Any]] = []
        for payload in batch:
            embeds.extend(payload.get("embeds", []))
        for index in range(0, len(embeds), 10):
            payload = {
                "embeds": embeds[index : index + 10],
                "allowed_mentions": {"parse": []},
            }
            try:
                self._transport(payload)
            except Exception as exc:  # never recurse through logging
                print(f"log webhook delivery failed: {exc}", file=sys.stderr)

    def _post(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Oddargen-Logger/1.0",
        }
        for attempt in range(2):
            req = request.Request(self.url, data=body, headers=headers)
            try:
                with request.urlopen(req, timeout=self.timeout) as response:
                    response.read()
                return
            except error.HTTPError as exc:
                if exc.code == 429 and attempt == 0:
                    time.sleep(min(_retry_after(exc), 30.0))
                    continue
                print(f"log webhook returned HTTP {exc.code}", file=sys.stderr)
                return
            except (error.URLError, TimeoutError, OSError) as exc:
                print(f"log webhook unreachable: {exc}", file=sys.stderr)
                return

    def close(self) -> None:
        self._stopping = True
        with contextlib.suppress(queue.Full):
            self._queue.put_nowait(None)
        self._thread.join(timeout=2.0)
        super().close()


def _remove_webhook_handler() -> None:
    global _webhook_handler
    if _webhook_handler is None:
        return
    logging.getLogger().removeHandler(_webhook_handler)
    _webhook_handler.close()
    _webhook_handler = None


def configure_logging(
    level: str = "INFO",
    log_file: Path | None = None,
    webhook_url: str | None = None,
) -> None:
    """Configure console, rotating file and optional Discord webhook output."""
    global _webhook_handler
    _remove_webhook_handler()

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        )
    if webhook_url is not None:
        try:
            _webhook_handler = DiscordWebhookHandler(webhook_url)
        except ValueError:
            print("Invalid LOG_WEBHOOK_URL; webhook logging is disabled", file=sys.stderr)
        else:
            handlers.append(_webhook_handler)

    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        datefmt=DATE_FORMAT,
        handlers=handlers,
        force=True,
    )
    logging.getLogger("discord").setLevel(logging.WARNING)
    logging.getLogger("discord.http").setLevel(logging.WARNING)
    logger.info(
        "Logging configured level=%s file=%s webhook=%s",
        level,
        log_file or "disabled",
        "enabled" if _webhook_handler is not None else "disabled",
    )


def set_webhook_url(url: str | None) -> None:
    """Enable, replace or disable the console log webhook at runtime."""
    global _webhook_handler
    _remove_webhook_handler()
    if url is None:
        return
    _webhook_handler = DiscordWebhookHandler(url)
    logging.getLogger().addHandler(_webhook_handler)


def get_webhook_url() -> str | None:
    return _webhook_handler.url if _webhook_handler is not None else None
