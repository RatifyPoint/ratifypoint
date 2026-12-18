"""UTC instants for knowledge. Legacy calendar days use the local calendar."""

import re
from datetime import UTC, date, datetime, time, timedelta

_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def instant(text: str) -> str:
    """Parse an explicitly zoned timestamp and return a comparable UTC second."""
    if not _TIMESTAMP.fullmatch(text):
        raise ValueError("expected YYYY-MM-DDTHH:MM:SSZ or a numeric UTC offset")
    try:
        stamp = datetime.fromisoformat(text)
        if text[-1] != "Z" and (int(text[-5:-3]) > 23 or int(text[-2:]) > 59):
            raise ValueError("invalid UTC offset")
        return stamp.astimezone(UTC).isoformat().replace("+00:00", "Z")
    except (OverflowError, ValueError) as exc:
        raise ValueError(f"invalid timestamp {text!r}") from exc


def boundary(text: str, *, end: bool = False) -> str:
    """Map an inclusive calendar day or precise [start, end) bound to UTC."""
    if len(text) != 10:
        return instant(text)
    day = date.fromisoformat(text)
    if day.isoformat() != text:
        raise ValueError(f"invalid date {text!r}")
    if end:
        if day == date.max:
            return "9999-12-31T23:59:59Z"
        day += timedelta(days=1)
    return (
        datetime.combine(day, time.min)
        .astimezone(UTC)
        .isoformat()
        .replace("+00:00", "Z")
    )
