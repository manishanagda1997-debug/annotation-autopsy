"""Translation of one Live_Event payload into a Live_Event_Envelope (live-activity-recorder, task 2.1).

The payload models are strict, forbid unknown fields and hold no ``task_expectation`` field, so a payload that carries
one is refused as an unknown field and nothing is built. The receiver side sets ``task_expectation`` itself from the
Task_Switches through the existing Stage 6 mapping. References come from the Stage 6 HMAC method with a salt read at
run time only. Issues name field paths and error types and never a submitted value.
"""
from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from annotation_autopsy.watch.formats import (
    Code,
    Count,
    FocusInterval,
    FocusReason,
    LiveEventEnvelope,
    PasteEvent,
    ServiceMatch,
    Sha256,
    TaskSwitches,
    Timestamp,
    _Record,
    _whole_second_end,
    plain_issues,
)
from annotation_autopsy.watch.identity import MIN_SALT_CHARS, References, Salt, SaltError
from annotation_autopsy.watch.observations import _expectation

SALT_ENV_NAME = "WATCH_REPORT_SALT"
DEFAULT_SALT_VERSION = "live1"
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
_TaskId = str


class TranslationError(ValueError):
    """A payload or a salt is refused. ``issues`` hold field paths and error types, never a value."""

    def __init__(self, issues: Sequence[str]) -> None:
        self.issues = list(issues)
        super().__init__("; ".join(self.issues))


# ---------------------------------------------------------------- raw payload models (no task_expectation field)
class FocusPayload(_Record):
    kind: Literal["focus_interval"]
    event_id: Code
    task_id: _TaskId | None
    start: Timestamp
    end: Timestamp
    monotonic_duration_ms: Count
    reason: FocusReason
    complete: bool


class ServicePayload(_Record):
    kind: Literal["service_match"]
    event_id: Code
    task_id: _TaskId | None
    service_id: Code
    observed_at: Timestamp
    duration_ms: Count
    list_version: Code
    list_sha256: Sha256
    complete: bool


class PastePayload(_Record):
    kind: Literal["paste_event"]
    event_id: Code
    task_id: _TaskId
    observed_at: Timestamp
    character_count_before: Count
    character_count_after: Count


_MODELS: dict[str, type[_Record]] = {
    "focus_interval": FocusPayload, "service_match": ServicePayload, "paste_event": PastePayload,
}


# ---------------------------------------------------------------- salt
def references_from_environment(environ: Mapping[str, str] | None = None, salt_file: Path | None = None,
                                salt_version: str = DEFAULT_SALT_VERSION) -> References:
    """Build the reference set from a salt file outside the repository or ``WATCH_REPORT_SALT``.

    Raises ``TranslationError`` when no salt of at least 32 characters exists. The message never holds the salt.
    """
    env = os.environ if environ is None else environ
    if salt_file is not None:
        resolved = salt_file.resolve()
        if resolved == _REPOSITORY_ROOT or _REPOSITORY_ROOT in resolved.parents:
            raise TranslationError(["salt_file: inside_repository"])
        try:
            value = salt_file.read_text(encoding="utf-8")
        except OSError:
            raise TranslationError(["salt_file: unreadable"]) from None
    else:
        value = env.get(SALT_ENV_NAME, "")
    try:
        return References(Salt(value), salt_version)
    except SaltError:
        raise TranslationError([f"salt: shorter_than_{MIN_SALT_CHARS}_characters_or_missing"]) from None


# ---------------------------------------------------------------- focus merge (Requirement 4.3, 4.4)
def _overlap(a: FocusPayload, b: FocusPayload) -> bool:
    return a.start <= b.end and b.start <= a.end


def merge_focus(notifications: Sequence[FocusPayload]) -> list[FocusPayload]:
    """Merge an overlapping ``document_hidden`` and ``window_blur`` pair of one task into reason ``both``.

    The merged interval starts at the earlier start and ends at the later end. Intervals that do not overlap, belong
    to different tasks or carry the same reason stay separate. Output is ordered by start.
    """
    merged: list[FocusPayload] = []
    for item in sorted(notifications, key=lambda n: (n.start, n.end, n.event_id)):
        for index, kept in enumerate(merged):
            if (kept.task_id == item.task_id and {kept.reason, item.reason} == {"document_hidden", "window_blur"}
                    and _overlap(kept, item)):
                merged[index] = FocusPayload(
                    kind="focus_interval", event_id=kept.event_id, task_id=kept.task_id,
                    start=min(kept.start, item.start), end=max(kept.end, item.end),
                    monotonic_duration_ms=max(kept.monotonic_duration_ms, item.monotonic_duration_ms), reason="both",
                    complete=kept.complete and item.complete)
                break
        else:
            merged.append(item)
    return merged


# ---------------------------------------------------------------- translation
def parse_payload(payload: object) -> FocusPayload | ServicePayload | PastePayload:
    """Validate the field shape. Raises ``TranslationError`` with plain issues."""
    if not isinstance(payload, dict):
        raise TranslationError(["payload: not_an_object"])
    kind = payload.get("kind")
    model = _MODELS.get(kind) if isinstance(kind, str) else None
    if model is None:
        raise TranslationError(["kind: unknown_or_missing"])
    try:
        parsed: Any = model.model_validate(payload)
    except ValidationError as error:
        raise TranslationError(plain_issues(error)) from None
    _check_times(parsed)
    return parsed


def _seconds(start: str, end: str) -> int:
    return int((datetime.strptime(end, _TIME_FORMAT) - datetime.strptime(start, _TIME_FORMAT)).total_seconds())


def _check_times(parsed: FocusPayload | ServicePayload | PastePayload) -> None:
    if not isinstance(parsed, FocusPayload):
        return
    span = _seconds(parsed.start, parsed.end)
    if span < 0:
        raise TranslationError(["end: before_start"])
    if abs(parsed.monotonic_duration_ms - span * 1000) >= 1000:
        raise TranslationError(["monotonic_duration_ms: disagrees_with_start_and_end"])


def translate_event(payload: object, *, session_ref: str, refs: References,
                    switches: TaskSwitches | None = None) -> LiveEventEnvelope:
    """Turn one raw payload into a ``LiveEventEnvelope`` around an unchanged Watch_Formats record."""
    parsed = parse_payload(payload)
    task_id = parsed.task_id
    switch_map = {switches.task_ref: switches} if switches is not None else {}
    expectation = _expectation(parsed.kind, task_id, switch_map, refs)
    identity = f"live/{parsed.kind}/{task_id or ''}/{parsed.event_id}"
    common: dict[str, Any] = {
        "kind": parsed.kind, "observation_ref": refs.ref("constructed", identity),
        "evidence_ref": refs.ref("evidence", identity), "task_ref": refs.ref("task", task_id) if task_id else None,
        "task_expectation": expectation,
    }
    last_confirmed: str | None = None
    complete = True
    try:
        if isinstance(parsed, FocusPayload):
            complete = parsed.complete
            last_confirmed = None if complete else parsed.end
            observation: FocusInterval | ServiceMatch | PasteEvent = FocusInterval(
                **common, start=parsed.start, end=parsed.end, monotonic_duration_ms=parsed.monotonic_duration_ms,
                reason=parsed.reason, complete=parsed.complete)
        elif isinstance(parsed, ServicePayload):
            complete = parsed.complete
            last_confirmed = None if complete else _whole_second_end(parsed.observed_at, parsed.duration_ms)
            observation = ServiceMatch(
                **common, service_id=parsed.service_id, observed_at=parsed.observed_at,
                duration_ms=parsed.duration_ms, list_version=parsed.list_version, list_sha256=parsed.list_sha256)
        else:
            observation = PasteEvent(
                **common, observed_at=parsed.observed_at, character_count_before=parsed.character_count_before,
                character_count_after=parsed.character_count_after,
                computed_change=parsed.character_count_after - parsed.character_count_before)
        return LiveEventEnvelope(
            format_id="annotation-autopsy-watch-live-event-envelope", format_version="1.0",
            envelope_ref=refs.ref("constructed", f"live-envelope/{session_ref}/{parsed.event_id}"),
            session_ref=session_ref, provenance="own_live_session", event_id=parsed.event_id, complete=complete,
            last_confirmed_at=last_confirmed, observation=observation)
    except ValidationError as error:
        raise TranslationError(plain_issues(error)) from None
