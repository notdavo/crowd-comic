"""Unit tests for round timing (D12) and GET /api/time (no DB)."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from crowdcomic.rounds import next_close_at


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-16T00:00:00+00:00", "2026-12-16T18:00:00+00:00"),  # 18 h away
        ("2026-12-16T06:00:00+00:00", "2026-12-16T18:00:00+00:00"),  # exactly 12 h: ok
        ("2026-12-16T06:00:01+00:00", "2026-12-17T18:00:00+00:00"),  # under 12 h: next day
        ("2026-12-16T17:55:00+00:00", "2026-12-17T18:00:00+00:00"),
        ("2026-12-16T18:00:00+00:00", "2026-12-17T18:00:00+00:00"),
        ("2026-12-31T23:00:00+00:00", "2027-01-01T18:00:00+00:00"),  # year rollover
        ("2026-12-16T20:00:00-05:00", "2026-12-17T18:00:00+00:00"),  # 01:00 UTC on the 17th
    ],
)
def test_next_close_at_is_daily_1800_utc_with_12h_minimum(now: str, expected: str) -> None:
    got = next_close_at(datetime.fromisoformat(now))
    assert got == datetime.fromisoformat(expected)
    assert got.tzinfo == UTC


def test_next_close_at_always_leaves_min_open_and_under_36h() -> None:
    start = datetime(2026, 12, 16, tzinfo=UTC)
    for minutes in range(0, 24 * 60, 7):
        now = start + timedelta(minutes=minutes)
        open_for = next_close_at(now) - now
        assert timedelta(hours=12) <= open_for <= timedelta(hours=36)


def test_next_close_at_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        next_close_at(datetime(2026, 12, 16))  # naive on purpose


def test_next_close_at_accepts_other_zones() -> None:
    tz = timezone(timedelta(hours=9))
    assert next_close_at(datetime(2026, 12, 17, 3, 0, tzinfo=tz)).isoformat() == (
        "2026-12-17T18:00:00+00:00"  # 18:00 UTC on the 16th is under 12 h away
    )


async def test_time_endpoint_returns_utc_now_uncached(client: AsyncClient) -> None:
    before = datetime.now(UTC)
    res = await client.get("/api/time")
    after = datetime.now(UTC)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    now = datetime.fromisoformat(res.json()["now"])
    assert now.utcoffset() == timedelta(0)
    assert before <= now <= after
    assert set(res.json()) == {"now"}
