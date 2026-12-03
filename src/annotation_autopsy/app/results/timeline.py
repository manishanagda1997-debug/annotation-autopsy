"""Constructed timeline view (app-results Requirement 11.1, 11.2 and 11.4).

Turns the validated constructed observations into rows in time order. A row holds only the event kind, its time, the
values its fixed sentence needs and its task expectation. Every reference is dropped here, so the page has nothing that
could tie an event to a simulated annotator or flag, and no URL, page title, domain or clipboard text exists to show.
"""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.watch.formats import ConstructedObservations


@dataclass(frozen=True)
class TimelineEvent:
    time: str
    sentence_key: str  # results-catalogue key of the event's fixed sentence
    values: dict[str, object]
    incomplete: bool
    expectation: str  # one of the Stage 6 task expectations


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.0f}"


def timeline_events(observations: ConstructedObservations) -> list[TimelineEvent]:
    rows: list[tuple[str, int, TimelineEvent]] = []
    for index, o in enumerate(observations.observations):
        if o.kind == "focus_interval":
            event = TimelineEvent(o.start, f"results.timeline.focus.{o.reason}", {"seconds": _seconds(o.monotonic_duration_ms)},
                                  not o.complete, o.task_expectation)
        elif o.kind == "service_match":
            event = TimelineEvent(o.observed_at, "results.timeline.service",
                                  {"service": o.service_id, "seconds": _seconds(o.duration_ms)}, False, o.task_expectation)
        else:
            event = TimelineEvent(o.observed_at, "results.timeline.paste", {"change": f"{o.computed_change:+d}",
                                  "before": o.character_count_before, "after": o.character_count_after}, False, o.task_expectation)
        rows.append((event.time, index, event))
    return [event for _, _, event in sorted(rows, key=lambda row: (row[0], row[1]))]
