"""Monitor parsing, history, fan-out and HTTP surface."""

from __future__ import annotations

import json

from aiohttp.test_utils import TestClient, TestServer

from config import Settings
from modules.monitor.collector import Sample, parse_stats
from modules.monitor.store import HistoryStore
from modules.monitor.web import create_app


def make_sample(ts: float = 1.0, cpu: float = 5.0, rx: int = 1000) -> Sample:
    return Sample(
        ts=ts,
        state="running",
        cpu=cpu,
        memory=50 * 1048576,
        memory_limit=256 * 1048576,
        disk=40 * 1048576,
        net_rx=rx,
        net_tx=500,
        uptime_ms=60_000,
    )


def make_settings(**env: str) -> Settings:
    return Settings(_env_file=None, DISCORD_TOKEN="test", MONITOR_ENABLED="true", **env)


def test_parse_stats_payload() -> None:
    payload = {
        "state": "running",
        "cpu_absolute": 12.5,
        "memory_bytes": 123456,
        "memory_limit_bytes": 268435456,
        "disk_bytes": 999,
        "network": {"rx_bytes": 10, "tx_bytes": 20},
        "uptime": 4242,
    }
    sample = parse_stats(json.dumps(payload))
    assert sample is not None
    assert sample.state == "running"
    assert sample.cpu == 12.5
    assert sample.memory == 123456
    assert sample.memory_limit == 268435456
    assert sample.disk == 999
    assert sample.net_rx == 10
    assert sample.net_tx == 20
    assert sample.uptime_ms == 4242


def test_parse_stats_ignores_garbage() -> None:
    assert parse_stats("not json") is None
    assert parse_stats(json.dumps([1, 2])) is None
    assert parse_stats({"state": "running"}) is not None


def test_sample_rates() -> None:
    first = make_sample(ts=10.0, rx=1000)
    second = make_sample(ts=12.0, rx=3000)
    data = second.to_dict(previous=first)
    assert data["rx_rate"] == 1000.0
    assert data["tx_rate"] == 0.0


def test_sample_rates_ignore_counter_reset() -> None:
    first = make_sample(ts=10.0, rx=3000)
    second = make_sample(ts=12.0, rx=1000)
    assert second.to_dict(previous=first)["rx_rate"] == 0.0


async def test_history_store_snapshot_and_fanout() -> None:
    store = HistoryStore(maxlen=10)
    queue = store.subscribe()
    await store.append(make_sample(ts=1.0))
    event, payload = queue.get_nowait()
    assert event == "sample"
    assert payload["cpu"] == 5.0
    snapshot = store.snapshot()
    assert len(snapshot["samples"]) == 1
    assert snapshot["state"] == "running"
    store.unsubscribe(queue)


async def test_history_store_maxlen() -> None:
    store = HistoryStore(maxlen=10)
    for i in range(20):
        await store.append(make_sample(ts=float(i)))
    assert len(store.snapshot()["samples"]) == 10


async def test_web_health_and_history() -> None:
    store = HistoryStore()
    await store.append(make_sample())
    app = create_app(store, make_settings())
    async with TestClient(TestServer(app)) as client:
        assert (await client.get("/healthz")).status == 200
        response = await client.get("/api/history")
        data = await response.json()
        assert len(data["samples"]) == 1
        assert data["cpu_limit"] == 25.0
        assert (await client.get("/")).status == 200


async def test_web_token_required() -> None:
    store = HistoryStore()
    app = create_app(store, make_settings(MONITOR_TOKEN="secret"))
    async with TestClient(TestServer(app)) as client:
        assert (await client.get("/api/history")).status == 401
        assert (await client.get("/api/history?token=secret")).status == 200
        assert (await client.get("/healthz")).status == 200
