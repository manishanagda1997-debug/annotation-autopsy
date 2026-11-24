"""Task 2.11: property tests of the validator (hypothesis, fixed-seed profile from tests/conftest.py)."""

from __future__ import annotations

from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.report.constructed_samples import serialise, with_changes, without
from annotation_autopsy.report.dossier_format import OUTCOMES, RECOMMENDED_ACTIONS
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes, validate_dossier_object
from annotation_autopsy.report.forbidden_keys import DEMOGRAPHIC_TOKENS, is_demographic_key
from tests.dossier.test_dossier_models import REQUIRED_PATHS
from tests.support.dossier_tools import codes, run, set_timing_finding, valid

BASE = valid()
SKIPPED_TOP_LEVEL = {("format_id",), ("dossier_format_version",)}  # these are refused earlier, under S2 and S3
REQUIRED_BELOW_THE_TOP = [p for p in REQUIRED_PATHS if p not in SKIPPED_TOP_LEVEL]

CONTAINERS: list[tuple[str | int, ...]] = [
    (),
    ("case",),
    ("case", "submission"),
    ("guideline_ref",),
    ("reviewer_record",),
    ("system_assessment",),
    ("system_assessment", "recommended_human_action"),
    ("evidence_cards", 0),
    ("evidence_cards", 1, "detail"),
    ("evidence_cards", 2, "detail", "history_window"),
]
LOWER_NAMES = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=3, max_size=12)
SAFE_TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs", "Cc")), max_size=40)


JSON_LEAVES = st.none() | st.booleans() | st.integers(min_value=-(10**6), max_value=10**6) | st.floats(allow_nan=False, allow_infinity=False) | st.text(max_size=20)
JSON_VALUES = st.recursive(JSON_LEAVES, lambda children: st.lists(children, max_size=4) | st.dictionaries(st.text(max_size=12), children, max_size=5), max_leaves=20)


def put(obj: dict[str, Any], container: tuple[str | int, ...], key: str, value: Any = 1) -> dict[str, Any]:
    return with_changes(obj, [*container, key], value)


@given(path=st.sampled_from(REQUIRED_BELOW_THE_TOP))
def test_property_removing_any_required_field_names_that_path(path: tuple[str | int, ...]) -> None:
    result = run(without(BASE, list(path)))
    assert not result.ok and result.dossier is None
    assert any(issue.code == "S4" and issue.path == path for issue in result.issues)


@given(container=st.sampled_from(CONTAINERS), key=LOWER_NAMES)
def test_property_unknown_key_at_app_minor_is_rejected(container: tuple[str | int, ...], key: str) -> None:
    known = BASE
    for step in container:
        known = known[step]
    if key in known or is_demographic_key(key) or key == "human_decision":
        return
    result = run(put(BASE, container, key))
    assert [i.code for i in result.errors] == ["S7"] and result.errors[0].path == (*container, key)


@given(container=st.sampled_from(CONTAINERS), token=st.sampled_from(sorted(DEMOGRAPHIC_TOKENS)), prefix=st.sampled_from(["", "rater_", "worker_"]))
def test_property_demographic_named_key_at_any_depth_is_rejected(container: tuple[str | int, ...], token: str, prefix: str) -> None:
    result = run(put(BASE, container, prefix + token))
    assert [i.code for i in result.errors] == ["S8"] and result.dossier is None


@given(value=st.text(max_size=30).filter(lambda s: s not in OUTCOMES))
def test_property_outcome_outside_the_four_is_rejected(value: str) -> None:
    result = run(with_changes(BASE, ["system_assessment", "provisional_outcome"], value))
    assert [i.code for i in result.errors] == ["S4"]


@given(value=st.text(max_size=30).filter(lambda s: s not in RECOMMENDED_ACTIONS))
def test_property_action_outside_the_five_is_rejected(value: str) -> None:
    result = run(with_changes(BASE, ["system_assessment", "recommended_human_action", "action"], value))
    assert [i.code for i in result.errors] == ["S4"]


@given(
    direction=st.sampled_from(["supports_reviewer_reason", "contradicts_reviewer_reason", "context_only"]),
    state=st.sampled_from(["time_related", "not_time_related", "no_category", "record_unavailable"]),
)
def test_property_timing_direction_other_than_context_only_needs_time_related_category(direction: str, state: str) -> None:
    list_name = {"supports_reviewer_reason": "supporting_evidence", "contradicts_reviewer_reason": "contradicting_evidence", "context_only": "context_evidence"}[direction]
    obj = set_timing_finding(BASE, direction, list_name)
    if state in {"time_related", "not_time_related"}:
        obj = with_changes(with_changes(obj, ["reviewer_record", "reason_category"], state), ["reviewer_record", "reason_category_source"], "sidecar column reason_type")
    elif state == "record_unavailable":
        record = dict(obj["reviewer_record"])
        record.update(availability="unavailable", reason_code="qc_sidecar_missing", reviewer_id=None, reviewer_decision=None, decision_class=None, reviewer_reason=None, guideline_version=None, reviewed_at=None)
        obj = with_changes(obj, ["reviewer_record"], record)
    allowed = direction == "context_only" or state == "time_related"
    assert ("C19" not in codes(run(obj))) == allowed


@given(task_type=SAFE_TEXT, answer=SAFE_TEXT, note=SAFE_TEXT, with_notes=st.booleans())
def test_property_valid_dossier_round_trips_through_the_models_unchanged(task_type: str, answer: str, note: str, with_notes: bool) -> None:
    obj = with_changes(with_changes(BASE, ["case", "task_type"], task_type), ["case", "submission", "answer_text"], answer)
    if with_notes:
        obj = with_changes(obj, ["notes"], [note])
    result = run(obj)
    assert result.ok and result.dossier is not None
    assert result.dossier.model_dump(mode="json", exclude_unset=True) == obj


@given(path=st.sampled_from(REQUIRED_BELOW_THE_TOP), key=LOWER_NAMES)
def test_property_validation_is_deterministic(path: tuple[str | int, ...], key: str) -> None:
    obj = put(without(BASE, list(path)), (), key)
    assert run(obj) == run(obj)


def all_paths(data: Any, prefix: tuple[str | int, ...] = ()) -> list[tuple[str | int, ...]]:
    """Paths of every value inside ``data``, containers included."""
    found: list[tuple[str | int, ...]] = []
    if isinstance(data, dict):
        for key, value in data.items():
            found.append((*prefix, key))
            found.extend(all_paths(value, (*prefix, key)))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            found.append((*prefix, index))
            found.extend(all_paths(value, (*prefix, index)))
    return found


MUTATION_PATHS = all_paths(BASE)


@given(path=st.sampled_from(MUTATION_PATHS), value=JSON_VALUES, version=st.sampled_from(["1.0", "1.1", "1.7"]))
def test_property_a_mutated_dossier_never_makes_the_validator_raise(path: tuple[str | int, ...], value: Any, version: str) -> None:
    obj = with_changes(with_changes(BASE, ["dossier_format_version"], version), list(path), value)
    result = validate_dossier_object(obj)
    assert result.dossier is None or result.ok
    assert [i.code for i in result.issues] == [i.code for i in validate_dossier_object(obj).issues]


@given(data=st.binary(max_size=3000))
def test_property_validator_never_raises_on_arbitrary_bytes(data: bytes) -> None:
    result = validate_dossier_bytes(data)
    assert not result.ok and result.dossier is None


@given(obj=st.dictionaries(st.sampled_from(sorted(BASE) + ["format_id", "dossier_format_version", "extra"]), JSON_VALUES, max_size=8))
def test_property_validator_never_raises_on_arbitrary_objects(obj: dict[str, Any]) -> None:
    result = validate_dossier_object(obj)
    assert result.dossier is None or result.ok
    assert serialise(obj)  # the object is JSON, so the byte-level entry point sees the same content
