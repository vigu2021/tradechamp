from datetime import UTC, datetime
from typing import Final, NewType

UtcDateTime = NewType("UtcDateTime", datetime)

UNIX_EPOCH: Final = UtcDateTime(datetime(1970, 1, 1, tzinfo=UTC))


def to_utc(moment: datetime) -> UtcDateTime:
    """The only way to make a `UtcDateTime`. Raises `ValueError` if `moment` has no time zone."""
    if moment.utcoffset() is None:
        message = "A time needs a time zone"
        raise ValueError(message)

    return UtcDateTime(moment.astimezone(UTC))
