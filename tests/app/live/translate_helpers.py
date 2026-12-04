"""Made-up payload strategies and references for the translation tests (live-activity-recorder, tasks 2.2 to 2.7)."""
from __future__ import annotations

from datetime import datetime, timedelta

from hypothesis import strategies as st

from annotation_autopsy.watch.identity import References, Salt

SALT = "made-up-salt-for-live-tests-0123456789abcdef"
OTHER_SALT = "another-made-up-salt-for-tests-fedcba9876543210"
SESSION_REF = "a" * 64
FORMAT = "%Y-%m-%dT%H:%M:%SZ"
SHA = "b" * 64


def refs(salt: str = SALT) -> References:
    return References(Salt(salt), "live1")


def stamp(moment: datetime) -> str:
    return moment.strftime(FORMAT)


EVENT_IDS = st.from_regex(r"^[a-z0-9][a-z0-9_.-]{0,30}$", fullmatch=True)
TASK_IDS = st.from_regex(r"^[a-z][a-z0-9-]{0,20}$", fullmatch=True)
MOMENTS = st.datetimes(min_value=datetime(2025, 1, 1), max_value=datetime(2026, 12, 31)).map(
    lambda d: d.replace(microsecond=0))
COUNTS = st.integers(min_value=0, max_value=100_000)


@st.composite
def focus_payloads(draw: st.DrawFn, reason: str | None = None) -> dict:
    start = draw(MOMENTS)
    span = draw(st.integers(min_value=0, max_value=3600))
    extra = draw(st.integers(min_value=0, max_value=999))
    return {
        "kind": "focus_interval", "event_id": draw(EVENT_IDS), "task_id": draw(st.one_of(st.none(), TASK_IDS)),
        "start": stamp(start), "end": stamp(start + timedelta(seconds=span)),
        "monotonic_duration_ms": span * 1000 + extra,
        "reason": reason or draw(st.sampled_from(["document_hidden", "window_blur", "both"])),
        "complete": draw(st.booleans()),
    }


@st.composite
def service_payloads(draw: st.DrawFn) -> dict:
    return {
        "kind": "service_match", "event_id": draw(EVENT_IDS), "task_id": draw(st.one_of(st.none(), TASK_IDS)),
        "service_id": draw(st.from_regex(r"^[a-z][a-z0-9]{0,10}$", fullmatch=True)),
        "observed_at": stamp(draw(MOMENTS)), "duration_ms": draw(st.integers(min_value=0, max_value=7_200_000)),
        "list_version": "v1", "list_sha256": SHA, "complete": draw(st.booleans()),
    }


@st.composite
def paste_payloads(draw: st.DrawFn) -> dict:
    return {
        "kind": "paste_event", "event_id": draw(EVENT_IDS), "task_id": draw(TASK_IDS),
        "observed_at": stamp(draw(MOMENTS)), "character_count_before": draw(COUNTS),
        "character_count_after": draw(COUNTS),
    }


VALID_PAYLOADS = st.one_of(focus_payloads(), service_payloads(), paste_payloads())
