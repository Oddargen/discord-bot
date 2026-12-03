"""In-memory history and subscriber fan-out for the monitor dashboard."""

from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from typing import Any

from modules.monitor.collector import Sample


class HistoryStore:
    """Keep the recent samples and push new ones to every SSE subscriber."""

    def __init__(self, maxlen: int = 720) -> None:
        self._samples: deque[Sample] = deque(maxlen=max(10, maxlen))
        self._subscribers: set[asyncio.Queue[tuple[str, dict[str, Any]]]] = set()
        self._state = "unknown"
        self._source = "starting"
        self._error: str | None = None

    @property
    def state(self) -> str:
        return self._state

    @property
    def source(self) -> str:
        return self._source

    @property
    def error(self) -> str | None:
        return self._error

    def set_source(self, source: str) -> None:
        if source == self._source:
            return
        self._source = source
        self._notify_meta()

    def set_state(self, state: str) -> None:
        if state == self._state:
            return
        self._state = state
        self._notify_meta()

    def set_error(self, error: str | None) -> None:
        if error == self._error:
            return
        self._error = error
        self._notify_meta()

    async def append(self, sample: Sample) -> None:
        previous = self._samples[-1] if self._samples else None
        self._samples.append(sample)
        self._state = sample.state
        self._fanout("sample", sample.to_dict(previous=previous))

    def latest(self) -> Sample | None:
        return self._samples[-1] if self._samples else None

    def snapshot(self) -> dict[str, Any]:
        previous: Sample | None = None
        samples: list[dict[str, Any]] = []
        for sample in self._samples:
            samples.append(sample.to_dict(previous=previous))
            previous = sample
        return {
            "samples": samples,
            "state": self._state,
            "source": self._source,
            "error": self._error,
        }

    def subscribe(self) -> asyncio.Queue[tuple[str, dict[str, Any]]]:
        queue: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue(maxsize=64)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[tuple[str, dict[str, Any]]]) -> None:
        self._subscribers.discard(queue)

    def _notify_meta(self) -> None:
        self._fanout(
            "meta",
            {"state": self._state, "source": self._source, "error": self._error},
        )

    def _fanout(self, event: str, payload: dict[str, Any]) -> None:
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            queue.put_nowait((event, payload))
