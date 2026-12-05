"""Stats snapshots and growth chart rendering."""

from __future__ import annotations

import modules.stats.chart as chart
from modules.stats.chart import render_growth
from modules.stats.migrations import MIGRATIONS
from modules.stats.repository import Snapshot, StatsRepository


async def test_snapshot_history_and_latest(database) -> None:
    await database.migrate("stats", MIGRATIONS)
    repo = StatsRepository(database)

    first = await repo.add(1, members=10, text_channels=2, voice_channels=1, roles=4, boosts=0)
    second = await repo.add(1, members=12, text_channels=3, voice_channels=1, roles=4, boosts=1)
    assert second > first

    history = await repo.history(1, 30)
    assert [snapshot.members for snapshot in history] == [10, 12]
    latest = await repo.latest(1)
    assert latest is not None
    assert latest.members == 12
    assert latest.boosts == 1
    assert await repo.latest(2) is None


async def test_invite_tracking(database) -> None:
    await database.migrate("stats", MIGRATIONS)
    repo = StatsRepository(database)

    assert await repo.invite_count(1, 42) == 0
    await repo.add_invite_join(1, 100, 42, "abc")
    await repo.add_invite_join(1, 101, 42, "abc")
    await repo.add_invite_join(1, 102, 43, "def")

    assert await repo.invite_count(1, 42) == 2
    invited = await repo.invited_by(1, 100)
    assert invited is not None
    assert invited.inviter_id == 42
    assert invited.code == "abc"
    assert invited.joined_at.tzinfo is not None
    assert len(await repo.recent_invites(1, 42)) == 2
    assert await repo.top_inviters(1) == [(42, 2), (43, 1)]
    assert await repo.invited_by(1, 999) is None


async def test_growth_chart_is_png() -> None:
    snapshots = [
        Snapshot(1, 1, "2026-12-01 10:00:00", 10, 2, 1, 4, 0),
        Snapshot(2, 1, "2026-12-02 10:00:00", 14, 2, 1, 4, 0),
        Snapshot(3, 1, "2026-12-03 10:00:00", 12, 3, 1, 4, 1),
    ]
    png = render_growth(snapshots, "Test server")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) > 1000


def test_growth_chart_downsamples_dense_history() -> None:
    snapshots = [
        Snapshot(
            index + 1,
            1,
            f"2026-12-{(index % 28) + 1:02d} {index % 24:02d}:00:00",
            100 + index // 20,
            2,
            1,
            4,
            0,
        )
        for index in range(1440)
    ]
    png = render_growth(snapshots, "Dense server", 30)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) > 1000


def test_growth_chart_falls_back_when_xy_fails(monkeypatch) -> None:
    snapshots = [
        Snapshot(1, 1, "2026-12-01 10:00:00", 10, 2, 1, 4, 0),
        Snapshot(2, 1, "2026-12-02 10:00:00", 14, 2, 1, 4, 0),
    ]

    def fail(*args, **kwargs):
        raise RuntimeError("xy unavailable")

    monkeypatch.setattr(chart, "_render_growth_xy", fail)
    png = render_growth(snapshots, "Test server", 7)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(png) > 1000
