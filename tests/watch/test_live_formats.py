"""Stage 13 task 1: the two live-recorder formats (made-up values only)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch import formats as f

R = "a" * 64
R2 = "b" * 64
R3 = "c" * 64
T0 = "2026-12-04T10:00:00Z"
T1 = "2026-12-04T10:00:30Z"
ENVELOPE_ID = "annotation-autopsy-watch-live-event-envelope"
TIMING_ID = "annotation-autopsy-watch-practice-demo-timing"
PRE_LIVE = Path(__file__).resolve().parents[1] / "fixtures" / "watch_schemas_pre_live.json"


def focus(**over: object) -> dict:
    data = {"kind": "focus_interval", "observation_ref": R, "evidence_ref": R2, "task_ref": R3, "start": T0, "end": T1,
            "monotonic_duration_ms": 30000, "reason": "document_hidden", "complete": True, "task_expectation": "unknown"}
    data.update(over)
    return data


def service(**over: object) -> dict:
    data = {"kind": "service_match", "observation_ref": R, "evidence_ref": R2, "task_ref": None, "service_id": "svc-one",
            "observed_at": T0, "duration_ms": 30000, "list_version": "v1", "list_sha256": R3,
            "task_expectation": "not_expected"}
    data.update(over)
    return data


def paste(**over: object) -> dict:
    data = {"kind": "paste_event", "observation_ref": R, "evidence_ref": R2, "task_ref": R3, "observed_at": T0,
            "character_count_before": 10, "character_count_after": 25, "computed_change": 15,
            "task_expectation": "expected"}
    data.update(over)
    return data


def envelope(observation: dict | None = None, **over: object) -> dict:
    data = {"format_id": ENVELOPE_ID, "format_version": "1.0", "envelope_ref": R, "session_ref": R2,
            "provenance": "own_live_session", "event_id": "evt-0001", "complete": True, "last_confirmed_at": None,
            "observation": observation if observation is not None else focus()}
    data.update(over)
    return data


def timing(**over: object) -> dict:
    data = {"format_id": TIMING_ID, "format_version": "1.0", "timing_ref": R, "task_ref": R2, "started_at": T0,
            "submitted_at": None}
    data.update(over)
    return data


def refused(data: dict) -> list[str]:
    with pytest.raises(f.FormatError) as caught:
        f.validate_record(data)
    return caught.value.issues


# ---------------------------------------------------------------- registry and unchanged schemas

def test_both_formats_are_registered() -> None:
    assert f.FORMATS[ENVELOPE_ID] is f.LiveEventEnvelope
    assert f.FORMATS[TIMING_ID] is f.PracticeDemoTiming


def test_existing_schemas_are_unchanged_and_only_two_were_added() -> None:
    before = json.loads(PRE_LIVE.read_text(encoding="utf-8"))
    after = json.loads(json.dumps(f.json_schemas()))
    assert len(before) == 17
    assert set(after) - set(before) == {ENVELOPE_ID, TIMING_ID}
    assert set(before) <= set(after)
    for name, schema in before.items():
        assert after[name] == schema, name


def test_existing_observation_models_gain_no_field() -> None:
    assert set(f.FocusInterval.model_fields) == set(focus())
    for model in (f.FocusInterval, f.ServiceMatch, f.PasteEvent):
        assert "provenance" not in model.model_fields
        assert "last_confirmed_at" not in model.model_fields
        assert "started_at" not in model.model_fields
        assert "submitted_at" not in model.model_fields


def test_practice_times_appear_only_in_practice_demo_timing() -> None:
    names = {"started_at", "submitted_at"}
    for model in (f.FocusInterval, f.ServiceMatch, f.PasteEvent, f.LiveEventEnvelope):
        assert not names & set(model.model_fields), model.__name__
    assert names <= set(f.PracticeDemoTiming.model_fields)
    # an observation carrying a practice time is refused inside an envelope
    assert refused(envelope(focus(started_at=T0)))
    assert refused(envelope(paste(submitted_at=T1)))


# ---------------------------------------------------------------- envelope: presence, type, unknown fields

ENVELOPE_FIELDS = ["format_id", "format_version", "envelope_ref", "session_ref", "provenance", "event_id", "complete",
                   "last_confirmed_at", "observation"]


@pytest.mark.parametrize("observation", [focus(), service(), paste()])
def test_valid_envelope_round_trips(observation: dict) -> None:
    record = f.validate_record(envelope(observation))
    assert json.loads(record.model_dump_json()) == envelope(observation)
    assert f.validate_record(json.loads(record.model_dump_json())) == record


@pytest.mark.parametrize("name", ENVELOPE_FIELDS)
def test_envelope_missing_field_is_refused(name: str) -> None:
    data = envelope()
    del data[name]
    assert refused(data)


@pytest.mark.parametrize("name,value", [
    ("format_version", "2.0"), ("envelope_ref", "xyz"), ("session_ref", 5), ("provenance", "constructed_example"),
    ("event_id", "Bad Id"), ("complete", "yes"), ("last_confirmed_at", "2026-12-04"), ("observation", "text"),
])
def test_envelope_wrong_type_or_value_is_refused(name: str, value: object) -> None:
    assert refused(envelope(**{name: value}))


def test_envelope_unknown_field_is_refused_and_value_not_echoed() -> None:
    issues = refused(envelope(extra_field="secret-value-123"))
    assert issues == ["extra_field: extra_forbidden"]
    assert "secret-value-123" not in " ".join(issues)


def test_envelope_observation_unknown_field_is_refused() -> None:
    assert refused(envelope(focus(url="made-up")))


def test_envelope_observation_needs_its_own_task_expectation() -> None:
    data = focus()
    del data["task_expectation"]
    assert refused(envelope(data))


# ---------------------------------------------------------------- envelope: completeness rules

def test_complete_envelope_needs_null_last_confirmed_at() -> None:
    assert refused(envelope(last_confirmed_at=T1))


def test_incomplete_envelope_needs_last_confirmed_at() -> None:
    assert refused(envelope(focus(complete=False), complete=False, last_confirmed_at=None))


def test_incomplete_focus_interval_end_equals_last_confirmed() -> None:
    good = envelope(focus(complete=False), complete=False, last_confirmed_at=T1)
    assert f.validate_record(good).complete is False
    assert refused(envelope(focus(complete=False), complete=False, last_confirmed_at="2026-12-04T10:00:31Z"))


def test_incomplete_service_match_end_equals_last_confirmed() -> None:
    good = envelope(service(), complete=False, last_confirmed_at=T1)
    assert f.validate_record(good)
    assert refused(envelope(service(duration_ms=29000), complete=False, last_confirmed_at=T1))


def test_paste_event_is_always_complete() -> None:
    assert refused(envelope(paste(), complete=False, last_confirmed_at=T0))


def test_focus_interval_and_envelope_must_agree_on_completeness() -> None:
    assert refused(envelope(focus(complete=False)))
    assert refused(envelope(focus(complete=True), complete=False, last_confirmed_at=T1))


# ---------------------------------------------------------------- PracticeDemoTiming

TIMING_FIELDS = ["format_id", "format_version", "timing_ref", "task_ref", "started_at", "submitted_at"]


@pytest.mark.parametrize("submitted", [None, T1])
def test_timing_round_trips(submitted: str | None) -> None:
    data = timing(submitted_at=submitted)
    record = f.validate_record(data)
    assert json.loads(record.model_dump_json()) == data
    assert f.validate_record(json.loads(record.model_dump_json())) == record


@pytest.mark.parametrize("name", TIMING_FIELDS)
def test_timing_missing_field_is_refused(name: str) -> None:
    data = timing()
    del data[name]
    assert refused(data)


@pytest.mark.parametrize("name,value", [
    ("format_version", "3.1"), ("timing_ref", "short"), ("task_ref", None), ("started_at", "2026-12-04T10:00:00"),
    ("started_at", None), ("submitted_at", 12), ("submitted_at", "2026-13-04T10:00:00Z"),
])
def test_timing_wrong_type_or_value_is_refused(name: str, value: object) -> None:
    assert refused(timing(**{name: value}))


def test_timing_unknown_field_is_refused() -> None:
    assert refused(timing(provenance="own_live_session")) == ["provenance: extra_forbidden"]


# ---------------------------------------------------------------- properties

stamps = st.integers(min_value=0, max_value=3_000_000).map(
    lambda s: f._whole_second_end("2026-01-01T00:00:00Z", s * 1000))
refs = st.text(alphabet="0123456789abcdef", min_size=64, max_size=64)
event_ids = st.from_regex(r"^[a-z0-9][a-z0-9_.-]{0,63}$", fullmatch=True)


@st.composite
def envelopes(draw: st.DrawFn) -> dict:
    kind = draw(st.sampled_from(["focus", "service", "paste"]))
    expectation = draw(st.sampled_from(["expected", "not_expected", "unknown", "unavailable"]))
    base = {"observation_ref": draw(refs), "evidence_ref": draw(refs), "task_expectation": expectation}
    complete = kind == "paste" or draw(st.booleans())
    start = draw(stamps)
    seconds = draw(st.integers(min_value=0, max_value=5000))
    end = f._whole_second_end(start, seconds * 1000)
    if kind == "focus":
        obs = {"kind": "focus_interval", "task_ref": draw(st.none() | refs), "start": start, "end": end,
               "monotonic_duration_ms": seconds * 1000, "reason": draw(st.sampled_from(["document_hidden", "window_blur", "both"])),
               "complete": complete, **base}
    elif kind == "service":
        obs = {"kind": "service_match", "task_ref": draw(st.none() | refs), "service_id": "svc-one", "observed_at": start,
               "duration_ms": seconds * 1000, "list_version": "v1", "list_sha256": draw(refs), **base}
    else:
        before, after = draw(st.integers(0, 10**6)), draw(st.integers(0, 10**6))
        obs = {"kind": "paste_event", "task_ref": draw(st.none() | refs), "observed_at": start,
               "character_count_before": before, "character_count_after": after, "computed_change": after - before, **base}
    return envelope(obs, envelope_ref=draw(refs), session_ref=draw(refs), event_id=draw(event_ids), complete=complete,
                    last_confirmed_at=None if complete else end)


@settings(max_examples=100, deadline=None)
@given(envelopes())
def test_envelope_round_trip_property(data: dict) -> None:
    """**Validates: Requirements 9.11, 9.13, 15.17**"""
    record = f.validate_record(copy.deepcopy(data))
    again = f.validate_record(json.loads(record.model_dump_json()))
    assert again == record
    assert json.loads(again.model_dump_json()) == data


@settings(max_examples=50, deadline=None)
@given(refs, refs, stamps, st.none() | stamps)
def test_timing_round_trip_property(timing_ref: str, task_ref: str, started: str, submitted: str | None) -> None:
    """**Validates: Requirements 9.11, 9.13, 15.17**"""
    data = timing(timing_ref=timing_ref, task_ref=task_ref, started_at=started, submitted_at=submitted)
    record = f.validate_record(data)
    assert json.loads(f.validate_record(json.loads(record.model_dump_json())).model_dump_json()) == data
