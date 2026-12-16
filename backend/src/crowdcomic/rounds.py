"""Round timing (decision D12: rounds close at a fixed daily UTC time).

A round closes at the first ROUND_CLOSE_UTC that leaves it open for at least MIN_OPEN, so a
round opened at 17:55 UTC doesn't close five minutes later: it runs until 18:00 the next day.
"""

from datetime import UTC, datetime, time, timedelta

ROUND_CLOSE_UTC = time(18, 0)
MIN_OPEN = timedelta(hours=12)


def next_close_at(
    now: datetime, close_at: time = ROUND_CLOSE_UTC, min_open: timedelta = MIN_OPEN
) -> datetime:
    """The first daily `close_at` (UTC) that is at least `min_open` after `now`."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    earliest = now.astimezone(UTC) + min_open
    candidate = datetime.combine(earliest.date(), close_at, tzinfo=UTC)
    if candidate < earliest:
        candidate += timedelta(days=1)
    return candidate
