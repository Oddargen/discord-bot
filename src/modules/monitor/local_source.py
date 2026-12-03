"""Fallback collector reading the container's cgroup and /proc files.

Used when no panel API key is configured, or when the panel rejects the key.
It reports the same shape of sample as the websocket collector so the
dashboard does not care where the numbers come from.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

from modules.monitor.collector import Sample

if TYPE_CHECKING:
    from modules.monitor.store import HistoryStore

logger = logging.getLogger(__name__)

CGROUP = Path("/sys/fs/cgroup")
CONTAINER_ROOT = Path("/home/container")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def memory_bytes() -> tuple[int, int]:
    """Return ``(used, limit)`` from cgroup v2, then cgroup v1."""
    usage = _read(CGROUP / "memory.current").strip()
    if usage.isdigit():
        limit_text = _read(CGROUP / "memory.max").strip()
        return int(usage), int(limit_text) if limit_text.isdigit() else 0

    usage = _read(CGROUP / "memory/memory.usage_in_bytes").strip()
    limit = _read(CGROUP / "memory/memory.limit_in_bytes").strip()
    return (int(usage) if usage.isdigit() else 0, int(limit) if limit.isdigit() else 0)


def cpu_usage_us() -> int | None:
    for line in _read(CGROUP / "cpu.stat").splitlines():
        if line.startswith("usage_usec "):
            with contextlib.suppress(ValueError):
                return int(line.split()[1])
    value = _read(CGROUP / "cpuacct/cpuacct.usage").strip()
    return int(value) // 1000 if value.isdigit() else None


def net_bytes() -> tuple[int, int]:
    """Sum RX and TX byte counters over every non-loopback interface."""
    rx = tx = 0
    for line in _read(Path("/proc/net/dev")).splitlines()[2:]:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        if name.strip() == "lo":
            continue
        fields = rest.split()
        if len(fields) < 9:
            continue
        with contextlib.suppress(ValueError):
            rx += int(fields[0])
            tx += int(fields[8])
    return rx, tx


def disk_used() -> int:
    total = 0
    for path in CONTAINER_ROOT.rglob("*"):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except OSError:
            continue
    return total


def uptime_ms() -> int:
    """Server uptime from the container's PID 1 start time."""
    try:
        btime = 0
        for line in _read(Path("/proc/stat")).splitlines():
            if line.startswith("btime "):
                btime = int(line.split()[1])
                break
        after_comm = _read(Path("/proc/1/stat")).rsplit(")", 1)[1].split()
        start_ticks = int(after_comm[19])
        clock_ticks = os.sysconf("SC_CLK_TCK")
        return max(0, int((time.time() - (btime + start_ticks / clock_ticks)) * 1000))
    except (OSError, ValueError, IndexError):
        return 0


class LocalCollector:
    """Sample the container every few seconds without the panel API."""

    def __init__(self, store: HistoryStore, interval: float = 3.0) -> None:
        self._store = store
        self._interval = max(1.0, interval)
        self._disk = 0
        self._disk_at = 0.0

    def _disk_value(self, now: float) -> int:
        if now - self._disk_at > 60:
            self._disk = disk_used()
            self._disk_at = now
        return self._disk

    async def run(self) -> None:
        self._store.set_source("local (/proc + cgroup)")
        previous_ts = time.time()
        previous_cpu = cpu_usage_us()
        while True:
            await asyncio.sleep(self._interval)
            now = time.time()
            cpu = cpu_usage_us()
            rx, tx = net_bytes()
            dt = max(now - previous_ts, 0.001)
            cpu_percent = 0.0
            if cpu is not None and previous_cpu is not None:
                cpu_percent = max(0.0, (cpu - previous_cpu) / (dt * 1_000_000) * 100)
            memory, memory_limit = memory_bytes()
            sample = Sample(
                ts=now,
                state="running",
                cpu=cpu_percent,
                memory=memory,
                memory_limit=memory_limit,
                disk=self._disk_value(now),
                net_rx=rx,
                net_tx=tx,
                uptime_ms=uptime_ms(),
            )
            await self._store.append(sample)
            previous_ts = now
            previous_cpu = cpu
