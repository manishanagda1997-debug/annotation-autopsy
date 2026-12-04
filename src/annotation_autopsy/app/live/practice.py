"""The practice task of the live recorder (live-activity-recorder, task 9.2; Requirement 11).

One fixed question, three Task_Switches that default to unknown, and the PracticeDemoTiming of each attempt. Every open
of the practice page is one attempt with its own identifier. The start time is recorded when the attempt opens and the
submit time when Submit is selected. The timing lives only in a PracticeDemoTiming record: it is never added to a focus
interval, service match, paste event or envelope. No function here accepts, reads or stores answer text.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from annotation_autopsy.app.live.store import LiveStore
from annotation_autopsy.watch.formats import PracticeDemoTiming, TaskSwitches
from annotation_autopsy.watch.identity import References

ATTEMPT_ID = re.compile(r"^practice-[0-9a-f]{16}$")
SWITCH_VALUES = ("true", "false", "unknown")
# (TaskSwitches field, form field), in display order.
SWITCH_FIELDS = (("ai_tools_part_of_task", "ai_tools"), ("copy_paste_expected", "copy_paste"),
                 ("outside_editor_allowed", "outside_editor"))
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class PracticeAttempt:
    """One open of the practice page. Holds identifiers and settings, never answer text."""

    task_id: str
    task_ref: str
    started_at: str
    switches: TaskSwitches


def new_attempt_id() -> str:
    return f"practice-{secrets.token_hex(8)}"


def is_attempt_id(value: object) -> bool:
    return isinstance(value, str) and ATTEMPT_ID.match(value) is not None


def read_switch_values(args: Mapping[str, str]) -> dict[str, str]:
    """The three Task_Switch values from form fields. A missing or unrecognised value is ``unknown``."""
    values = {}
    for _field, form_name in SWITCH_FIELDS:
        value = args.get(form_name, "unknown")
        values[form_name] = value if value in SWITCH_VALUES else "unknown"
    return values


def build_switches(refs: References, task_id: str, values: Mapping[str, str]) -> TaskSwitches:
    return TaskSwitches(
        format_id="annotation-autopsy-watch-task-switches", format_version="1.0", task_ref=refs.ref("task", task_id),
        **{field: values[form_name] for field, form_name in SWITCH_FIELDS})  # type: ignore[arg-type]


def stamp(moment: datetime) -> str:
    return moment.strftime(TIME_FORMAT)


def open_attempt(store: LiveStore, refs: References, values: Mapping[str, str], now: datetime) -> PracticeAttempt:
    """Open one attempt and record its start time in a new PracticeDemoTiming. Raises ``StoreError`` on failure."""
    task_id = new_attempt_id()
    switches = build_switches(refs, task_id, values)
    started = stamp(now)
    store.add_practice_timing(PracticeDemoTiming(
        format_id="annotation-autopsy-watch-practice-demo-timing", format_version="1.0",
        timing_ref=refs.ref("constructed", f"practice-timing/{task_id}"), task_ref=switches.task_ref,
        started_at=started, submitted_at=None))
    return PracticeAttempt(task_id, switches.task_ref, started, switches)


def submit_attempt(store: LiveStore, refs: References, task_id: str, now: datetime) -> str:
    """Record the submit time of one attempt, once. Returns the submit time. Raises ``StoreError`` on failure."""
    submitted = stamp(now)
    store.record_practice_submit(refs.ref("task", task_id), submitted)
    return submitted
