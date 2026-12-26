import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from datetime import datetime\ndef close(at: datetime): ..."),
        ("app/signals/service.py", "from datetime import datetime\ndef closed_at() -> datetime | None: ..."),
        ("app/signals/service.py", "from datetime import datetime as moment\ndef close(at: moment): ..."),
        ("app/signals/service.py", "import datetime\ndef close(at: datetime.datetime): ..."),
        ("app/signals/service.py", "import datetime as dt\ndef close(at: dt.datetime): ..."),
        ("app/signals/service.py", "from datetime import datetime\ntype CloseTimes = list[datetime]"),
        ("app/signals/schemas.py", "from datetime import datetime\nclass Signal:\n    closed_at: datetime"),
        ("app/signals/models.py", "from datetime import datetime\nclass Signal(Base):\n    closed_at: Mapped[datetime] = mapped_column()"),
        ("app/core/clock.py", "from datetime import datetime\ndef now() -> datetime: ..."),
        ("app/signals/service.py", "from app.core.time import UtcDateTime\nclosed_at = UtcDateTime(moment)"),
        ("app/signals/service.py", "from app.core import time\nclosed_at = time.UtcDateTime(moment)"),
        ("app/signals/service.py", "from app.core.time import UtcDateTime as Moment"),
        ("app/signals/service.py", "closed_at = cast(UtcDateTime, moment)"),
        ("app/signals/service.py", "closed_at = typing.cast('UtcDateTime', moment)"),
        ("app/signals/service.py", "without_time_zone = closed_at.replace(tzinfo=None)"),
        ("app/signals/service.py", "local_time = closed_at.astimezone(new_york)"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str) -> None:
    assert len(broken_rules(path, source)) >= 1


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("app/signals/service.py", "from datetime import UTC, datetime\nclosed_at = to_utc(datetime.now(UTC))"),
        ("app/signals/service.py", "from datetime import timedelta\ndef close(at: UtcDateTime, delay: timedelta): ..."),
        ("app/signals/service.py", "day_start = closed_at.replace(hour=0, minute=0)\nsymbol = name.replace('-', '')"),
        ("app/signals/service.py", "price = cast(Decimal, value)"),
        ("app/signals/router.py", "async def read(until: AwareDatetime): await read_candles(until=to_utc(until))"),
        ("app/core/time.py", "from datetime import datetime\ndef to_utc(moment: datetime): return UtcDateTime(moment)"),
    ],
)
def test_allowed_code_passes(path: str, source: str) -> None:
    assert broken_rules(path, source) == []
