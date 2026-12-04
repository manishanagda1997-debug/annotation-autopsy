"""Stage 6 task 3: record formats (synthetic values only)."""

from __future__ import annotations

import copy

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch import formats as f

R = "a" * 64
R2 = "b" * 64
T = "2026-12-04T10:00:00Z"


def flag(**over: object) -> dict:
    data = {"format_id": "annotation-autopsy-watch-flag", "format_version": "1.0", "flag_ref": R, "annotator_ref": R2,
            "dataset_code": "simulation", "cohort_code": "evaluation", "signal_type": "stage5_pattern", "signal_code": "A1",
            "rule_version": "rules-v1", "evidence_refs": [], "evidence_metrics": {"tasks": 40}, "task_expectation": "unavailable",
            "supports": "Synthetic support sentence.", "cannot_establish": "Synthetic limit sentence.",
            "outcome_status": "awaiting_human_outcome"}
    data.update(over)
    return data


def release(**over: object) -> dict:
    data = {"format_id": "annotation-autopsy-watch-release-evidence", "format_version": "1.0", "release_evidence_ref": R,
            "project_ref": R2, "mode": "focus_mode", "privacy_assessment_result": "Synthetic result.", "notice_version": "n1",
            "notice_given_at": T, "consultation_not_done_reason": None, "retention_duration": "p30d", "jurisdiction": "gb",
            "international_transfer_applies": "no", "international_transfer_assessment_ref": None}
    for name in f.RELEASE_EVIDENCE_FIELDS:
        data.setdefault(name, R)
    data.update(over)
    return data


SAMPLES = {
    "annotation-autopsy-watch-flag": flag(),
    "annotation-autopsy-watch-release-evidence": release(),
    "annotation-autopsy-watch-activation": {"format_id": "annotation-autopsy-watch-activation", "format_version": "1.0",
                                            "project_ref": R2, "mode": "focus_mode", "activating_owner_ref": R,
                                            "activated_at": T, "notice_version": "n1", "release_evidence_ref": R},
    "annotation-autopsy-watch-flag-outcome": {"format_id": "annotation-autopsy-watch-flag-outcome", "format_version": "1.0",
                                              "outcome_ref": R, "investigation_case_ref": R2, "flag_ref": None,
                                              "outcome": "under_investigation", "person_role": "qc_member", "person_ref": R,
                                              "recorded_at": T, "written_reason": None, "correction_of_ref": None},
    "annotation-autopsy-watch-rule-decline": {"format_id": "annotation-autopsy-watch-rule-decline", "format_version": "1.0",
                                              "decline_ref": R, "proposal_ref": R2, "decider_ref": R, "decided_at": T,
                                              "reason": "Synthetic reason."},
}


def test_watch_schemas_match_design() -> None:
    schemas = f.json_schemas()
    expected = {"report", "flag", "coverage", "task-switches", "constructed-observations", "service-list", "flag-outcome",
                "evidence-feedback", "rule-proposal", "rule-change", "rule-decline", "rule-reversal", "release-evidence",
                "activation", "access-log", "score-input", "manifest"}
    expected |= {"live-event-envelope", "practice-demo-timing"}  # Stage 13 additions; the 17 above are unchanged
    assert set(schemas) == {f"annotation-autopsy-watch-{name}" for name in expected}
    for name, model in f.FORMATS.items():
        assert model.model_config["extra"] == "forbid" and "format_version" in model.model_fields, name
    assert set(f.METRIC_ALLOWLIST) == set(f.PATTERN_CODES)


@pytest.mark.parametrize("format_id", sorted(SAMPLES))
def test_unknown_and_missing_fields_are_rejected(format_id: str) -> None:
    f.validate_record(SAMPLES[format_id])
    with pytest.raises(f.FormatError):
        f.validate_record({**SAMPLES[format_id], "unexpected": 1})
    missing = dict(SAMPLES[format_id])
    missing.pop(next(k for k in missing if k not in ("format_id",)))
    with pytest.raises(f.FormatError):
        f.validate_record(missing)


@pytest.mark.parametrize("value", ["2026-12-04 10:00:00Z", "2026-12-04T10:00:00", "2026-02-30T10:00:00Z", "2026-12-04T10:00:00.5Z"])
def test_malformed_timestamps_are_rejected(value: str) -> None:
    with pytest.raises(f.FormatError):
        f.validate_record({**SAMPLES["annotation-autopsy-watch-rule-decline"], "decided_at": value})


@pytest.mark.parametrize("change", [{"flag_ref": "A" * 64}, {"flag_ref": "a" * 63}, {"format_version": "2.0"},
                                    {"evidence_metrics": {"tasks": 40, "frame": 1}}, {"task_expectation": "expected"},
                                    {"signal_code": None}])
def test_invalid_hashes_versions_metrics_and_states_are_rejected(change: dict) -> None:
    with pytest.raises(f.FormatError):
        f.validate_record(flag(**change))


def test_release_evidence_schema_covers_every_required_field() -> None:
    fields = set(f.ReleaseEvidence.model_fields)
    assert set(f.RELEASE_EVIDENCE_FIELDS) <= fields
    assert {"consultation_not_done_reason", "international_transfer_applies", "international_transfer_assessment_ref"} <= fields
    complete = f.validate_record(release())
    assert f.release_gate_problems(complete) == []
    for name in f.RELEASE_EVIDENCE_FIELDS:
        if name == "consultation_ref":
            continue
        assert name in f.release_gate_problems(f.validate_record(release(**{name: None}))), name
    assert "consultation_ref" in f.release_gate_problems(f.validate_record(release(consultation_ref=None)))
    assert f.release_gate_problems(f.validate_record(release(consultation_ref=None, consultation_not_done_reason="Synthetic."))) == []
    assert "international_transfer_assessment_ref" in f.release_gate_problems(
        f.validate_record(release(international_transfer_applies="unknown")))


def test_activation_references_release_evidence() -> None:
    activation = f.validate_record(SAMPLES["annotation-autopsy-watch-activation"])
    evidence = f.validate_record(release())
    assert f.activation_problems(activation, evidence) == []
    assert f.activation_problems(activation, None) == ["release_evidence_ref"]
    assert "mode_or_project" in f.activation_problems(activation, f.validate_record(release(mode="ai_tool_mode")))
    assert "notice_version" in f.activation_problems(activation, f.validate_record(release(notice_version="n2")))


def test_final_outcome_and_correction_need_a_reason() -> None:
    base = SAMPLES["annotation-autopsy-watch-flag-outcome"]
    with pytest.raises(f.FormatError):
        f.validate_record({**base, "outcome": "inconclusive"})
    with pytest.raises(f.FormatError):
        f.validate_record({**base, "correction_of_ref": R2})
    f.validate_record({**base, "outcome": "inconclusive", "written_reason": "Synthetic reason."})


def test_paste_change_must_match_counts() -> None:
    record = {"format_id": "annotation-autopsy-watch-constructed-observations", "format_version": "1.0",
              "provenance": "constructed_example", "salt_version": "v1",
              "unavailable_service_matches": 0,
              "observations": [{"kind": "paste_event", "observation_ref": R, "evidence_ref": R2, "task_ref": None, "observed_at": T,
                                "character_count_before": 10, "character_count_after": 25, "computed_change": 15,
                                "task_expectation": "unknown"}]}
    f.validate_record(record)
    bad = copy.deepcopy(record)
    bad["observations"][0]["computed_change"] = 14
    with pytest.raises(f.FormatError):
        f.validate_record(bad)


def test_limitation_statement_must_be_exact() -> None:
    with pytest.raises(Exception):
        f.Limitations(statement=f.LIMITATION_STATEMENT + " Extra.", stage5_limits=[])
    f.Limitations(statement=f.LIMITATION_STATEMENT, stage5_limits=[])


def test_validation_issues_never_echo_values() -> None:
    secret = "secretvalue12345"
    with pytest.raises(f.FormatError) as error:
        f.validate_record(flag(cohort_code=secret, supports=secret * 300, unexpected=secret))
    assert secret not in str(error.value) and all(secret not in issue for issue in error.value.issues)


@settings(max_examples=60, deadline=None)
@given(name=st.text(alphabet=st.characters(min_codepoint=97, max_codepoint=122), min_size=1, max_size=20),
       format_id=st.sampled_from(sorted(SAMPLES)))
def test_property_unknown_fields_are_rejected(name: str, format_id: str) -> None:
    sample = SAMPLES[format_id]
    if name in sample:
        return
    with pytest.raises(f.FormatError):
        f.validate_record({**sample, name: "x"})
