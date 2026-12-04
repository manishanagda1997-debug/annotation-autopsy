"""Display-only formatting of times and durations. Stored values are never changed.

A stored time that ends in ``Z`` is UTC and is shown with the label "UTC". A stored time without a zone is shown
without any zone label: the app never guesses a time zone. A value that cannot be read is shown as it was stored.
"""

from __future__ import annotations

import re
from datetime import datetime

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_TIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z)?$")


def format_time(value: object) -> str:
    """``2026-12-03T16:55:25Z`` -> ``3 Dec 2026, 16:55 UTC``; ``2026-01-15T11:00:00`` -> ``15 Jan 2026, 11:00``."""
    text = str(value)
    match = _TIME.match(text)
    if match is None:
        return text
    year, month, day, hour, minute, zulu = match.groups()
    try:
        datetime(int(year), int(month), int(day), int(hour), int(minute))
    except ValueError:
        return text
    shown = f"{int(day)} {MONTHS[int(month) - 1]} {year}, {hour}:{minute}"
    return shown + " UTC" if zulu else shown


def format_duration(value: object) -> str:
    """Milliseconds as ``1 min 35 s``. Anything that is not a non-negative number is shown as it was stored."""
    try:
        ms = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(value)
    if ms < 0 or ms != ms:
        return str(value)
    if ms < 1000:
        return f"{ms:g} ms"
    total = ms / 1000
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{int(hours)} h")
    if minutes:
        parts.append(f"{int(minutes)} min")
    if seconds or not parts:
        parts.append(f"{seconds:.1f}".rstrip("0").rstrip(".") + " s" if seconds != int(seconds) else f"{int(seconds)} s")
    return " ".join(parts)


def shown_time(value: str | None) -> str | None:
    """``format_time`` that keeps a missing value missing, so the view still reports it as not provided."""
    return None if value is None else format_time(value)
