from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.time import to_utc


def test_a_time_from_another_time_zone_becomes_the_same_moment_in_utc() -> None:
    singapore_time = datetime(2026, 12, 1, 8, 30, tzinfo=ZoneInfo("Asia/Singapore"))

    utc_time = to_utc(singapore_time)

    assert utc_time == singapore_time
    assert utc_time.tzinfo is UTC
    assert utc_time.hour == 0


def test_a_time_without_a_time_zone_is_refused() -> None:
    without_time_zone = datetime(2026, 12, 1, tzinfo=UTC).replace(tzinfo=None)

    with pytest.raises(ValueError, match="time zone"):
        to_utc(without_time_zone)
