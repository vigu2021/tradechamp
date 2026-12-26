import pytest

from tests.architecture.broken_rules import broken_rules


@pytest.mark.parametrize(
    ("path", "source", "expected_problem"),
    [
        ("app/signals/service.py", "from datetime import datetime\ndef close(at: datetime): ...", "the type of a time is UtcDateTime"),
        (
            "app/signals/service.py",
            "from datetime import datetime\ndef closed_at() -> datetime | None: ...",
            "the type of a time is UtcDateTime",
        ),
        (
            "app/signals/service.py",
            "from datetime import datetime as moment\ndef close(at: moment): ...",
            "the type of a time is UtcDateTime",
        ),
        ("app/signals/service.py", "import datetime\ndef close(at: datetime.datetime): ...", "the type of a time is UtcDateTime"),
        ("app/signals/service.py", "import datetime as dt\ndef close(at: dt.datetime): ...", "the type of a time is UtcDateTime"),
        ("app/signals/service.py", "from datetime import datetime\ntype CloseTimes = list[datetime]", "the type of a time is UtcDateTime"),
        (
            "app/signals/schemas.py",
            "from datetime import datetime\nclass Signal:\n    closed_at: datetime",
            "the type of a time is UtcDateTime",
        ),
        (
            "app/signals/models.py",
            "from datetime import datetime\nclass Signal(Base):\n    closed_at: Mapped[datetime] = mapped_column()",
            "the type of a time is UtcDateTime",
        ),
        ("app/core/clock.py", "from datetime import datetime\ndef now() -> datetime: ...", "the type of a time is UtcDateTime"),
        ("app/signals/service.py", "from app.core.time import UtcDateTime\nclosed_at = UtcDateTime(moment)", "this checks nothing"),
        ("app/signals/service.py", "from app.core import time\nclosed_at = time.UtcDateTime(moment)", "this checks nothing"),
        ("app/signals/service.py", "from app.core.time import UtcDateTime as Moment", "UtcDateTime keeps its name"),
        ("app/signals/service.py", "closed_at = cast(UtcDateTime, moment)", "this checks nothing"),
        ("app/signals/service.py", "closed_at = typing.cast('UtcDateTime', moment)", "this checks nothing"),
        ("app/signals/service.py", "without_time_zone = closed_at.replace(tzinfo=None)", "only to_utc changes a time zone"),
        ("app/signals/service.py", "local_time = closed_at.astimezone(new_york)", "only to_utc changes a time zone"),
    ],
)
def test_each_rule_catches_a_break(path: str, source: str, expected_problem: str) -> None:
    problems = broken_rules(path, source)

    assert problems != []
    assert all(expected_problem in problem for problem in problems)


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
