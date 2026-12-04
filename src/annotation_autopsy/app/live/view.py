"""View model of the Live_Session_Page (live-activity-recorder, task 9.3; Requirement 12).

Turns the validated envelopes of one session into rows in time order. A row holds the event kind, readable UTC times,
the duration, the label of the task expectation and the values its fixed sentence needs. It holds no reference, no
domain and no content. No row, count or flag combines events: each event is its own row, and nothing here scores,
ranks or alerts. Reading builds a view only; nothing is written.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from annotation_autopsy.watch.formats import LiveEventEnvelope

# The four signals of Requirement 1.7, with the mode that switches each one on (signal name, mode).
SIGNALS = (("page_hidden", "focus_mode"), ("window_blur", "focus_mode"), ("paste", "focus_mode"),
           ("service", "ai_tool_mode"))
LABELS = {"expected": "allowed", "not_expected": "not_allowed", "unknown": "unknown", "unavailable": "unknown"}
_STORED = "%Y-%m-%dT%H:%M:%SZ"


def utc_text(stored: str) -> str:
    """``2026-12-04T10:00:05Z`` -> ``2026-12-04 10:00:05 UTC``."""
    return datetime.strptime(stored, _STORED).strftime("%Y-%m-%d %H:%M:%S") + " UTC"


def _plus(stored: str, milliseconds: int) -> str:
    return utc_text((datetime.strptime(stored, _STORED) + timedelta(milliseconds=milliseconds)).strftime(_STORED))


def _seconds(milliseconds: int) -> str:
    return f"{milliseconds / 1000:.1f}"


@dataclass(frozen=True)
class EventRow:
    """One event of the page. ``kind`` selects the catalogue sentence; ``values`` fill its placeholders."""

    kind: str  # page_hidden, window_blur, both, service or paste
    values: dict[str, object]
    start: str
    end: str | None  # a confirmed end; None for an instant or an incomplete interval
    last_confirmed: str | None  # set only for an incomplete interval
    duration_seconds: str | None
    label: str  # allowed, not_allowed or unknown
    highlight: bool  # True if and only if the label is not_allowed
    sort_key: tuple[str, str]

    @property
    def incomplete(self) -> bool:
        return self.last_confirmed is not None


def _row(envelope: LiveEventEnvelope) -> EventRow:
    obs = envelope.observation
    label = LABELS[obs.task_expectation]
    last = utc_text(envelope.last_confirmed_at) if envelope.last_confirmed_at is not None else None
    values: dict[str, object] = {}
    end: str | None = None  # a confirmed end only; an incomplete interval never shows its stored end as confirmed
    duration: str | None = None
    if obs.kind == "focus_interval":
        start, kind = obs.start, ("page_hidden" if obs.reason == "document_hidden" else obs.reason)
        duration = _seconds(obs.monotonic_duration_ms)
        end = utc_text(obs.end) if last is None else None
    elif obs.kind == "service_match":
        start, kind, values = obs.observed_at, "service", {"service": obs.service_id}
        duration = _seconds(obs.duration_ms)
        end = _plus(obs.observed_at, obs.duration_ms) if last is None else None
    else:
        start, kind = obs.observed_at, "paste"
        change = f"{obs.computed_change:+d}" if obs.computed_change else "0"
        values = {"change": change, "before": obs.character_count_before, "after": obs.character_count_after}
    return EventRow(kind, values, utc_text(start), end, last, duration, label, label == "not_allowed",
                    (start, envelope.envelope_ref))


def event_rows(envelopes: list[LiveEventEnvelope]) -> list[EventRow]:
    """Rows in time order, ties broken by the stored record's reference so the order is stable."""
    return sorted((_row(e) for e in envelopes), key=lambda row: row.sort_key)


def signal_statuses(modes_on: list[str], rows: list[EventRow]) -> list[tuple[str, str]]:
    """(signal, status) for the four signals. A mode that is off is ``disabled``, never an absence of events."""
    seen = {
        "page_hidden": any(r.kind in ("page_hidden", "both") for r in rows),
        "window_blur": any(r.kind in ("window_blur", "both") for r in rows),
        "paste": any(r.kind == "paste" for r in rows),
        "service": any(r.kind == "service" for r in rows),
    }
    out = []
    for signal, mode in SIGNALS:
        if mode not in modes_on:
            out.append((signal, "disabled"))
        else:
            out.append((signal, "recorded" if seen[signal] else "none_observed"))
    return out
