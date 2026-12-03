"""Stage 6 task 7: constructed focus, service and paste observations and task switches."""

from __future__ import annotations

import json

import pytest

from annotation_autopsy.watch.formats import ManifestFile, ServiceList
from annotation_autopsy.watch.observations import (
    FOCUS_LABEL, SERVICE_LIMIT, ObservationError, ProjectModes, build_observations,
)
from annotation_autopsy.watch.patterns import build_pattern_flags
from tests.fixtures.watch_observations import (
    REFS, activation, both_modes, evidence, focus, paste, service, service_list, switches,
)
from tests.fixtures.watch_pattern_rows import rows


def build(**kw):  # noqa: ANN003, ANN201
    kw.setdefault("service_list", service_list())
    return build_observations(refs=REFS, modes=kw.pop("modes", both_modes()), **kw)


@pytest.mark.parametrize("mode,other", [("focus_mode", "ai_tool_mode"), ("ai_tool_mode", "focus_mode")])
def test_mode_off_by_default_and_has_separate_activation_record(mode: str, other: str) -> None:
    modes = ProjectModes()
    assert modes.enabled == {"focus_mode": False, "ai_tool_mode": False}
    with pytest.raises(ObservationError):
        modes.enable(activation(mode), None)  # no release evidence
    modes.enable(activation(mode), evidence(mode))
    assert modes.enabled[mode] and not modes.enabled[other]  # turning on one never turns on the other


def test_focus_mode_off_by_default_and_has_separate_activation_record() -> None:
    test_mode_off_by_default_and_has_separate_activation_record("focus_mode", "ai_tool_mode")
    with pytest.raises(ObservationError, match="Focus Mode is off"):
        build(focus=[focus()], modes=ProjectModes())


def test_ai_tool_mode_off_by_default_and_has_separate_activation_record() -> None:
    test_mode_off_by_default_and_has_separate_activation_record("ai_tool_mode", "focus_mode")
    with pytest.raises(ObservationError, match="AI-Tool Mode is off"):
        build(services=[service()], modes=ProjectModes())


def test_simultaneous_focus_signals_merge() -> None:
    out = build(focus=[focus(signal="document_hidden"), focus(example="f2", signal="window_blur", end="2026-12-04T10:00:40Z")])
    assert len(out.observations) == 1 and out.observations[0].reason == "both"
    assert out.observations[0].end == "2026-12-04T10:00:40Z"


def test_focus_uses_monotonic_duration() -> None:
    out = build(focus=[focus(ms=12345, end="2026-12-04T10:05:00Z")])
    assert out.observations[0].monotonic_duration_ms == 12345  # not the wall-clock difference
    assert FOCUS_LABEL == "window lost focus while the task page remained visible"


def test_termination_marks_interval_incomplete() -> None:
    assert build(focus=[focus(complete=False)]).observations[0].complete is False


def test_service_event_requires_list_hash() -> None:
    bad = ServiceList.model_validate({**service_list().model_dump(), "list_sha256": "0" * 64})
    with pytest.raises(ObservationError, match="fingerprint"):
        build(services=[service()], service_list=bad)
    out = build(services=[service(list_sha256="0" * 64), service(example="s2", service_id="unlisted")])
    assert out.observations == [] and out.unavailable_service_matches == 2  # unavailable, not suspicious


def test_service_event_has_no_domain_or_url() -> None:
    text = build(services=[service()]).model_dump_json()
    assert "service-a.example" not in text and "http" not in text
    with pytest.raises(ObservationError):
        build(services=[service(domain="service-a.example")])
    assert "does not establish" in SERVICE_LIMIT


def test_paste_event_has_no_content() -> None:
    with pytest.raises(ObservationError):
        build(pastes=[{**paste(), "clipboard_text": "never stored"}])
    assert "clipboard" not in build(pastes=[paste()]).model_dump_json()


def test_paste_length_change_uses_before_and_after_counts() -> None:
    assert build(pastes=[paste(before=120, after=480)]).observations[0].computed_change == 360


def test_constructed_observations_are_separate_and_unlinked() -> None:
    out = build(focus=[focus()], services=[service()], pastes=[paste()])
    flagged = {a.annotator_ref for a in build_pattern_flags(rows(), REFS, "rules-v1").annotator_reports}
    text = out.model_dump_json()
    assert out.provenance == "constructed_example" and "annotator_ref" not in text
    assert not any(ref in text for ref in flagged)
    assert len({o.evidence_ref for o in out.observations}) == 3


def test_manifest_lists_constructed_observation_provenance() -> None:
    entry = ManifestFile(name="constructed_observations.json", sha256="a" * 64, provenance="constructed_example")
    assert entry.provenance == "constructed_example"


def test_switch_marks_only_covered_evidence() -> None:
    out = build(focus=[focus()], services=[service()], pastes=[paste()], switches=[switches("task-1", ai="true")])
    kinds = {o.kind: o.task_expectation for o in out.observations}
    assert kinds == {"focus_interval": "unknown", "service_match": "expected", "paste_event": "unknown"}
    out = build(focus=[focus()], pastes=[paste()], switches=[switches("task-1", editor="true")])
    assert {o.kind: o.task_expectation for o in out.observations} == {"focus_interval": "expected", "paste_event": "expected"}


def test_expected_event_remains_visible() -> None:
    out = build(pastes=[paste()], switches=[switches("task-1", paste="true")])
    assert len(out.observations) == 1 and out.observations[0].task_expectation == "expected"


def test_missing_switch_stays_unknown() -> None:
    out = build(pastes=[paste()], switches=[switches("task-1", paste="false")])
    assert out.observations[0].task_expectation == "unknown"  # outside editor still unknown, not false
    assert build(pastes=[paste(task=None)]).observations[0].task_expectation == "unavailable"
    assert build(pastes=[paste(task="task-9")]).observations[0].task_expectation == "unavailable"


def test_worker_level_pattern_and_model_match_expectation_stays_unavailable() -> None:
    reports = build_pattern_flags(rows(), REFS, "rules-v1").annotator_reports
    assert {f.task_expectation for a in reports for f in a.flags} == {"unavailable"}


def test_events_never_join_into_a_conclusion() -> None:
    data = json.loads(build(focus=[focus()], services=[service()], pastes=[paste()]).model_dump_json())
    assert set(data) == {"format_id", "format_version", "provenance", "salt_version", "observations", "unavailable_service_matches"}
    assert all("conclusion" not in o and "flag_ref" not in o for o in data["observations"])
