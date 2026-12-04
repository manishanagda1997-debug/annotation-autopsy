"""Recorder_Model tests over the Shared_Test_Vectors and the recovery property.

Property 10: saved-state recovery retries until confirmed, then stops.
Property 11: an incomplete interval's stored end is its Last_Confirmed_Time.
Property 18 (model half): the model output equals the expected output of every vector.

**Validates: Requirements 3.13, 5.4, 5.11, 7.3 to 7.11, 15.9, 15.15, 15.19, 15.22**

Made-up data only. No network, no Node.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings, strategies as st

from tests.support import recorder_model as model

VECTORS_PATH = Path(__file__).resolve().parents[1] / "support" / "recorder_vectors.json"
VECTORS = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
GROUPS: dict[str, list[dict[str, Any]]] = VECTORS["groups"]
EXPECTED_GROUPS = (
    "paste_lengths",
    "interval_cutoffs",
    "service_matching",
    "duplicate_events",
    "session_code_expiry",
    "recovery_decisions",
    "off_switch",
)
CASES = [(group, index) for group, items in GROUPS.items() for index in range(len(items))]


def test_every_expected_group_is_present_and_not_empty() -> None:
    for group in EXPECTED_GROUPS:
        assert group in GROUPS, group
        assert len(GROUPS[group]) > 0, group


def test_every_declared_operation_has_a_model_implementation() -> None:
    assert set(VECTORS["schema"]["operations"]) <= set(model.OPERATIONS)


@pytest.mark.parametrize(("group", "index"), CASES)
def test_model_matches_expected_output(group: str, index: int) -> None:
    vector = GROUPS[group][index]
    assert model.run_vector(vector) == vector["expected"], f"group={group} index={index}"


def test_vector_count_is_the_sum_of_the_groups() -> None:
    assert len(CASES) == sum(len(items) for items in GROUPS.values())
    assert len(CASES) > 0


# Property 10


@given(st.lists(st.booleans(), min_size=1, max_size=30))
@settings(max_examples=100, deadline=None)
def test_recovery_retries_until_confirmed_then_stops(outcomes: list[bool]) -> None:
    """Retry on every unconfirmed outcome, remove at the first confirmation, then stop."""
    attempts = 0
    removed = False
    for confirmed in outcomes:
        decision = model.recovery_decision({"event_id": "ev-1", "confirmed": confirmed})
        assert decision["event_id"] == "ev-1"
        attempts += 1
        if decision["action"] == "remove":
            removed = True
            break
        assert decision["action"] == "retry"
    if True in outcomes:
        assert removed
        assert attempts == outcomes.index(True) + 1
    else:
        assert not removed
        assert attempts == len(outcomes)


@given(st.one_of(st.none(), st.booleans(), st.integers(), st.text(max_size=5)))
@settings(max_examples=100, deadline=None)
def test_only_exactly_true_removes_the_saved_state(value: Any) -> None:
    action = model.recovery_decision({"event_id": "e", "confirmed": value})["action"]
    assert (action == "remove") == (value is True)


# Property 11 (recovery side)


@given(
    start=st.integers(min_value=0, max_value=10**9),
    gap=st.integers(min_value=0, max_value=10**6),
    reason=st.sampled_from(model.FOCUS_REASONS),
)
@settings(max_examples=100, deadline=None)
def test_cut_off_interval_ends_at_last_confirmed_time(start: int, gap: int, reason: str) -> None:
    last = start + gap
    saved = {"kind": "focus", "event_id": "ev-a1", "start_ms": start, "last_confirmed_ms": last, "reason": reason}
    result = model.cut_off_interval({"saved": saved})
    assert result["ok"] is True
    payload = result["payload"]
    assert payload["end_ms"] == last == payload["last_confirmed_ms"]
    assert payload["duration_ms"] == last - start
    assert payload["complete"] is False


@given(start=st.integers(min_value=1, max_value=10**9), back=st.integers(min_value=1, max_value=10**6))
@settings(max_examples=50, deadline=None)
def test_cut_off_refuses_a_last_confirmed_time_before_the_start(start: int, back: int) -> None:
    saved = {"kind": "service", "event_id": "ev-a1", "start_ms": start, "last_confirmed_ms": start - min(back, start), "service_id": "svc"}
    if saved["last_confirmed_ms"] < start:
        assert model.cut_off_interval({"saved": saved}) == {"ok": False}


# Off switch and site matching


@given(st.lists(st.text(min_size=1, max_size=12), max_size=8))
@settings(max_examples=100, deadline=None)
def test_off_switch_clears_every_registered_listener_key_in_one_call(extra: list[str]) -> None:
    calls: list[str] = []
    table: dict[str, Any] = {key: (lambda k=key: calls.append(k)) for key in extra}
    stopped = model.stop_all_listeners(table)
    assert set(stopped) >= set(model.LISTENER_KEYS) | set(extra)
    assert len(stopped) == len(set(stopped))
    assert sorted(calls) == sorted(set(extra))
    assert len(calls) == len(set(calls))


@given(
    site=st.text(max_size=20),
    domains=st.lists(st.from_regex(r"[a-z]{1,8}\.test", fullmatch=True), max_size=5),
)
@settings(max_examples=100, deadline=None)
def test_a_site_matches_only_an_exact_list_entry(site: str, domains: list[str]) -> None:
    entries = [{"service_id": f"s{i}", "domain": d} for i, d in enumerate(domains)]
    result = model.match_service({"site": site, "entries": entries})
    folded = "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in site)
    if result["matched"]:
        assert folded in domains
    else:
        assert folded not in domains
        assert result["service_id"] is None
