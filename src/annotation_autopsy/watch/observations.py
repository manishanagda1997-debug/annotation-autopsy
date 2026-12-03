"""Constructed focus, AI-service and paste observations, modes and task switches (design section 4.4; Requirements 6 to 9).

Only constructed examples exist in Stage 6: no browser extension, clipboard listener, application monitor or real
feed. Observations get their own constructed references and evidence references, never link to a simulated Stage 5
annotator and never create a flag. Focus Mode and AI-Tool Mode are separate project settings, off by default; each is
turned on only with its own activation record whose release evidence passes the presence-only gate.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from annotation_autopsy.watch.formats import (
    ActivationRecord, ConstructedObservations, FocusInterval, PasteEvent, ReleaseEvidence, ServiceList, ServiceMatch,
    TaskSwitches, activation_problems,
)
from annotation_autopsy.watch.identity import References

FOCUS_LABEL = "window lost focus while the task page remained visible"
SERVICE_LIMIT = "A service match does not establish that the service produced submitted work."


class ObservationError(ValueError):
    """A constructed observation breaks a rule. The message names the rule only."""


@dataclass
class ProjectModes:
    """Focus Mode and AI-Tool Mode: separate, both off by default."""

    enabled: dict[str, bool] = field(default_factory=lambda: {"focus_mode": False, "ai_tool_mode": False})

    def enable(self, activation: ActivationRecord, evidence: ReleaseEvidence | None) -> None:
        problems = activation_problems(activation, evidence)
        if problems:
            raise ObservationError("activation refused: " + ", ".join(problems))
        self.enabled[activation.mode] = True  # never touches the other mode


def service_list_sha256(service_list: ServiceList) -> str:
    entries = [e.model_dump() for e in service_list.entries]
    return hashlib.sha256(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def check_service_list(service_list: ServiceList) -> None:
    if service_list.list_sha256 != service_list_sha256(service_list):
        raise ObservationError("service list fingerprint does not match its entries")
    ids = [e.service_id for e in service_list.entries]
    if len(set(ids)) != len(ids) or len({e.domain for e in service_list.entries}) != len(ids):
        raise ObservationError("service list repeats a service or domain")


@dataclass(frozen=True)
class FocusNotification:
    """One raw constructed focus notification before merging."""

    example_id: str
    task_id: str | None
    signal: str  # document_hidden or window_blur
    start: str
    end: str
    monotonic_duration_ms: int
    complete: bool  # False when browser termination or device sleep cut the interval off


def merge_focus(notifications: Sequence[FocusNotification]) -> list[list[FocusNotification]]:
    """Group notifications of the same active interval (same task and start); keep input order of first appearance."""
    groups: dict[tuple, list[FocusNotification]] = {}
    for n in notifications:
        if n.signal not in ("document_hidden", "window_blur"):
            raise ObservationError("focus signal must be document_hidden or window_blur")
        groups.setdefault((n.task_id, n.start), []).append(n)
    return list(groups.values())


def _expectation(kind: str, task_id: str | None, switches: dict[str, TaskSwitches], refs: References) -> str:
    if task_id is None:
        return "unavailable"
    record = switches.get(refs.ref("task", task_id))
    if record is None:
        return "unavailable"
    covering = {"service_match": ["ai_tools_part_of_task"], "paste_event": ["copy_paste_expected", "outside_editor_allowed"],
                "focus_interval": ["outside_editor_allowed"]}[kind]
    values = [getattr(record, name) for name in covering]
    if "true" in values:
        return "expected"
    if all(v == "false" for v in values):
        return "not_expected"
    return "unknown"


def build_observations(*, focus: Sequence[FocusNotification] = (), services: Sequence[dict] = (), pastes: Sequence[dict] = (),
                       service_list: ServiceList, switches: Sequence[TaskSwitches] = (), refs: References,
                       modes: ProjectModes) -> ConstructedObservations:
    """Build the constructed observations file. Events of a mode that is off are refused."""
    check_service_list(service_list)
    by_task = {s.task_ref: s for s in switches}
    listed = {e.service_id for e in service_list.entries}
    observations: list = []
    unavailable = 0
    if focus and not modes.enabled["focus_mode"]:
        raise ObservationError("Focus Mode is off")
    for group in merge_focus(focus):
        first = group[0]
        signals = {n.signal for n in group}
        task_ref = refs.ref("task", first.task_id) if first.task_id else None
        observations.append(FocusInterval(
            kind="focus_interval", observation_ref=refs.ref("constructed", first.example_id),
            evidence_ref=refs.ref("evidence", f"focus_interval/{first.example_id}"), task_ref=task_ref, start=first.start,
            end=max(n.end for n in group), monotonic_duration_ms=max(n.monotonic_duration_ms for n in group),
            reason="both" if len(signals) == 2 else next(iter(signals)), complete=all(n.complete for n in group),
            task_expectation=_expectation("focus_interval", first.task_id, by_task, refs)))
    if services and not modes.enabled["ai_tool_mode"]:
        raise ObservationError("AI-Tool Mode is off")
    for event in services:
        if set(event) - {"example_id", "task_id", "service_id", "observed_at", "duration_ms", "list_version", "list_sha256"}:
            raise ObservationError("a service event holds a field outside service, time, duration and list")
        if event["service_id"] not in listed or event["list_version"] != service_list.list_version \
                or event["list_sha256"] != service_list.list_sha256:
            unavailable += 1  # unknown or unlisted: unavailable, never suspicious and never proof of honest work
            continue
        observations.append(ServiceMatch(
            kind="service_match", observation_ref=refs.ref("constructed", event["example_id"]),
            evidence_ref=refs.ref("evidence", f"service_match/{event['example_id']}"),
            task_ref=refs.ref("task", event["task_id"]) if event.get("task_id") else None, service_id=event["service_id"],
            observed_at=event["observed_at"], duration_ms=event["duration_ms"], list_version=event["list_version"],
            list_sha256=event["list_sha256"],
            task_expectation=_expectation("service_match", event.get("task_id"), by_task, refs)))
    for event in pastes:
        if set(event) - {"example_id", "task_id", "observed_at", "character_count_before", "character_count_after"}:
            raise ObservationError("a paste event holds a field outside time and character counts")
        observations.append(PasteEvent(
            kind="paste_event", observation_ref=refs.ref("constructed", event["example_id"]),
            evidence_ref=refs.ref("evidence", f"paste_event/{event['example_id']}"),
            task_ref=refs.ref("task", event["task_id"]) if event.get("task_id") else None, observed_at=event["observed_at"],
            character_count_before=event["character_count_before"], character_count_after=event["character_count_after"],
            computed_change=event["character_count_after"] - event["character_count_before"],
            task_expectation=_expectation("paste_event", event.get("task_id"), by_task, refs)))
    return ConstructedObservations(format_id="annotation-autopsy-watch-constructed-observations", format_version="1.0",
                                   provenance="constructed_example", salt_version=refs.salt_version,
                                   observations=observations, unavailable_service_matches=unavailable)
