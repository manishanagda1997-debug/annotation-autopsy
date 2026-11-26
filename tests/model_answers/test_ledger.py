"""Budget_Ledger, buckets and ``may_send`` (Requirement 9, criteria 1, 2, 6 and 7; P9, P11)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.model_answers.budget import (
    BUCKET_LIMITS,
    AttemptKey,
    BudgetError,
    BudgetRefused,
    Ledger,
    LedgerError,
    Usage,
    may_send,
    within_hard_cap,
)

HARD = 10.0


def _ledger(tmp_path: Path) -> Ledger:
    return Ledger(tmp_path / "ledger.jsonl", clock=lambda: "2026-01-01T00:00:00.000000Z")


def _key(n: int, attempt: int = 1, run: str = "r1") -> AttemptKey:
    return AttemptKey(run, f"case{n}", attempt)


def _checked(ledger: Ledger) -> Usage:
    usage = ledger.usage()
    assert round(usage.planned_usd, 9) <= BUCKET_LIMITS["planned"]
    assert round(usage.contingency_usd, 9) <= BUCKET_LIMITS["contingency"]
    assert round(usage.total_usd, 9) <= HARD
    return usage


# ---------------------------------------------------------------- may_send


def test_may_send_allows_exactly_to_the_limit_and_refuses_above() -> None:
    assert may_send(Usage(7.0, 0.0), "planned", 1.0).allowed
    assert not may_send(Usage(7.0, 0.0), "planned", 1.01).allowed
    assert may_send(Usage(0.0, 1.5), "contingency", 0.5).allowed
    assert not may_send(Usage(0.0, 1.5), "contingency", 0.51).allowed


def test_a_bucket_never_lends() -> None:
    # The planned bucket is full while the contingency bucket is empty, and the reverse.
    assert not may_send(Usage(8.0, 0.0), "planned", 0.01).allowed
    assert not may_send(Usage(0.0, 2.0), "contingency", 0.01).allowed


def test_total_check_with_custom_limits() -> None:
    limits = {"planned": 8.0, "contingency": 8.0}
    assert not may_send(Usage(6.0, 3.5), "contingency", 1.0, limits=limits).allowed
    assert "Hard_Cap" in may_send(Usage(6.0, 3.5), "contingency", 1.0, limits=limits).reason


def test_within_hard_cap() -> None:
    assert within_hard_cap(9.0, 1.0) and not within_hard_cap(9.0, 1.01)


@pytest.mark.parametrize("cost", [-0.1, float("nan"), float("inf")])
def test_may_send_refuses_unusable_cost_values(cost: float) -> None:
    with pytest.raises(BudgetError):
        may_send(Usage(0, 0), "planned", cost)


def test_unknown_bucket_is_refused() -> None:
    with pytest.raises(BudgetError):
        may_send(Usage(0, 0), "other", 0.1)  # type: ignore[arg-type]


# ---------------------------------------------------------------- ledger basics


def test_missing_file_is_an_empty_ledger(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    assert ledger.read_lines() == [] and ledger.usage() == Usage(0.0, 0.0)


def test_reserve_then_actual_replaces_the_reservation(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    assert ledger.usage().planned_usd == 0.5 and len(ledger.unresolved()) == 1
    ledger.record_actual(_key(1), 0.2)
    assert ledger.usage().planned_usd == pytest.approx(0.2) and ledger.unresolved() == []
    lines = ledger.read_lines()
    assert [(x["seq"], x["kind"]) for x in lines] == [(1, "reserve"), (2, "actual")]
    assert "max_cost_usd" in lines[0] and "cost_usd" in lines[1]


def test_file_is_only_appended(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    before = ledger.path.read_bytes()
    ledger.record_actual(_key(1), 0.1)
    assert ledger.path.read_bytes().startswith(before)


def test_a_timeout_stays_reserved_until_a_correction(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "google", 0.75)
    # timeout: nothing is recorded, and later reads still charge the maximum
    assert ledger.usage().planned_usd == 0.75
    assert [s.key for s in ledger.unresolved()] == [_key(1)]
    ledger.record_correction(_key(1), 0.3)
    assert ledger.usage().planned_usd == pytest.approx(0.3) and ledger.unresolved() == []


def test_a_later_correction_replaces_an_actual(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    ledger.record_actual(_key(1), 0.4)
    ledger.record_correction(_key(1), 0.45)
    assert ledger.usage().planned_usd == pytest.approx(0.45)


def test_unsent_failure_costs_zero(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    ledger.record_unsent_failure(_key(1))
    assert ledger.usage().planned_usd == 0.0 and ledger.unresolved() == []


def test_a_retry_draws_on_the_contingency_bucket(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 7.9)
    ledger.record_actual(_key(1), 7.9)
    ledger.reserve("contingency", _key(1, attempt=2), "openai", 1.0)
    usage = ledger.usage()
    assert (usage.planned_usd, usage.contingency_usd) == (7.9, 1.0)


def test_a_bucket_does_not_lend_in_the_ledger(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 7.5)
    with pytest.raises(BudgetRefused):
        ledger.reserve("planned", _key(2), "openai", 0.6)  # the contingency bucket is empty and is not used
    assert len(ledger.read_lines()) == 1
    ledger.reserve("contingency", _key(3, 2), "openai", 2.0)
    with pytest.raises(BudgetRefused):
        ledger.reserve("contingency", _key(4, 2), "openai", 0.01)


def test_the_hard_cap_stops_a_reservation_even_inside_the_bucket(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 8.0)
    ledger.reserve("contingency", _key(2, 2), "openai", 2.0)
    for bucket, attempt in (("planned", 1), ("contingency", 2)):
        with pytest.raises(BudgetRefused):
            ledger.reserve(bucket, _key(9, attempt), "openai", 0.01)  # type: ignore[arg-type]


def test_a_refused_reservation_writes_nothing(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    with pytest.raises(BudgetRefused):
        ledger.reserve("planned", _key(1), "openai", 8.5)
    assert not ledger.path.exists()


def test_actual_without_a_reservation_is_refused(tmp_path: Path) -> None:
    with pytest.raises(LedgerError):
        _ledger(tmp_path).record_actual(_key(1), 0.1)


def test_double_reservation_of_one_attempt_is_refused(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.1)
    with pytest.raises(LedgerError):
        ledger.reserve("planned", _key(1), "openai", 0.1)


def test_a_negative_actual_is_refused(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.1)
    with pytest.raises(LedgerError):
        ledger.record_actual(_key(1), -0.1)


# ---------------------------------------------------------------- corrupt files stop the run


def _good(tmp_path: Path) -> Ledger:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    ledger.record_actual(_key(1), 0.2)
    return ledger


def test_interrupted_write_stops_the_run(tmp_path: Path) -> None:
    ledger = _good(tmp_path)
    with ledger.path.open("ab") as handle:
        handle.write(b'{"seq": 3, "kind": "reser')
    for call in (ledger.read_lines, ledger.usage, lambda: ledger.reserve("planned", _key(2), "openai", 0.1)):
        with pytest.raises(LedgerError):
            call()


def test_a_complete_but_broken_line_stops_the_run(tmp_path: Path) -> None:
    ledger = _good(tmp_path)
    with ledger.path.open("ab") as handle:
        handle.write(b"not json\n")
    with pytest.raises(LedgerError):
        ledger.usage()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(seq=5),
        lambda d: d.update(kind="refund"),
        lambda d: d.update(bucket="other"),
        lambda d: d.update(attempt=0),
        lambda d: d.update(attempt=True),
        lambda d: d.update(extra=1),
        lambda d: d.pop("run_id"),
        lambda d: d.update(max_cost_usd=-1),
        lambda d: d.update(max_cost_usd="1"),
        lambda d: d.update(provider=""),
    ],
)
def test_a_line_with_a_broken_field_stops_the_run(tmp_path: Path, mutate) -> None:
    ledger = _good(tmp_path)
    lines = [json.loads(x) for x in ledger.path.read_text(encoding="utf-8").splitlines()]
    mutate(lines[0])
    ledger.path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    with pytest.raises(LedgerError):
        ledger.usage()


def test_a_non_object_line_and_a_blank_line_stop_the_run(tmp_path: Path) -> None:
    for body in (b"[1]\n", b"\n"):
        path = tmp_path / f"l{len(body)}.jsonl"
        path.write_bytes(body)
        with pytest.raises(LedgerError):
            Ledger(path).read_lines()


def test_a_missing_line_breaks_the_sequence(tmp_path: Path) -> None:
    ledger = _good(tmp_path)
    lines = ledger.path.read_text(encoding="utf-8").splitlines()
    ledger.path.write_text(lines[1] + "\n", encoding="utf-8")  # drops line 1; seq now starts at 2
    with pytest.raises(LedgerError):
        ledger.read_lines()


def test_a_later_line_with_a_different_bucket_is_corrupt(tmp_path: Path) -> None:
    ledger = _ledger(tmp_path)
    ledger.reserve("planned", _key(1), "openai", 0.5)
    ledger.record_actual(_key(1), 0.2)
    lines = [json.loads(x) for x in ledger.path.read_text(encoding="utf-8").splitlines()]
    lines[1]["bucket"] = "contingency"
    ledger.path.write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    with pytest.raises(LedgerError):
        ledger.usage()


# ---------------------------------------------------------------- P9 and P11: property test

_op = st.tuples(
    st.sampled_from(["planned", "contingency"]),
    st.integers(0, 5),  # case number
    st.floats(0.0, 4.0, allow_nan=False, allow_infinity=False),  # maximum cost
    st.sampled_from(["ok", "unknown", "unsent", "corrected"]),
    st.floats(0.0, 1.0, allow_nan=False),  # share of the maximum that was really spent
)


@settings(max_examples=60, deadline=None)
@given(st.lists(_op, max_size=40))
def test_neither_bucket_nor_the_total_is_exceeded_in_any_sequence(tmp_path_factory, ops) -> None:
    ledger = _ledger(tmp_path_factory.mktemp("ledger"))
    counters: dict[int, int] = {}
    for bucket, case, cost, outcome, share in ops:
        counters[case] = counters.get(case, 0) + 1
        key = AttemptKey("run", f"case{case}", counters[case])
        decision = ledger.may_send(bucket, cost)  # type: ignore[arg-type]
        before = len(ledger.read_lines())
        try:
            ledger.reserve(bucket, key, "openai", cost)  # type: ignore[arg-type]
        except BudgetRefused:
            assert not decision.allowed and len(ledger.read_lines()) == before
            continue
        assert decision.allowed
        if outcome == "ok":
            ledger.record_actual(key, cost * share)
        elif outcome == "unsent":
            ledger.record_unsent_failure(key)
        elif outcome == "corrected":
            ledger.record_correction(key, cost * share)
        else:
            # P11: billing unknown, the reservation stays at its maximum
            assert ledger.states()[key].charged_usd == cost
        _checked(ledger)
    _checked(ledger)
    for state in ledger.unresolved():
        assert state.charged_usd >= 0
