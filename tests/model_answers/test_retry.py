"""``classify_error``, ``RetryPolicy`` and ``next_action`` (Requirement 10, criteria 5 and 6; P10, P18).

The policy is a pure function of the plan limits, the run counters and the result of one attempt.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.model_answers.providers.base import LIMIT_STOPS, RETRYABLE, ErrorClass
from annotation_autopsy.model_answers.retry import (
    RetryPolicy,
    RunCounters,
    classify_error,
    next_action,
    parse_retry_after,
)
from tests.model_answers.provider_support import make_plan, make_settings

POLICY = RetryPolicy(max_attempts=2, max_retries_per_run=3, max_consecutive_errors=3, backoff_seconds=(1.0, 2.0, 4.0), retry_after_cap_seconds=30.0)


# ---------------------------------------------------------------- classify_error: the closed table


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, ErrorClass.BAD_REQUEST), (402, ErrorClass.BAD_REQUEST), (404, ErrorClass.BAD_REQUEST),
        (408, ErrorClass.BAD_REQUEST), (409, ErrorClass.BAD_REQUEST), (413, ErrorClass.BAD_REQUEST),
        (422, ErrorClass.BAD_REQUEST), (301, ErrorClass.BAD_REQUEST), (307, ErrorClass.BAD_REQUEST),
        (401, ErrorClass.AUTH), (403, ErrorClass.AUTH),
        (429, ErrorClass.RATE_LIMIT),
        (500, ErrorClass.SERVER), (502, ErrorClass.SERVER), (503, ErrorClass.SERVER), (504, ErrorClass.SERVER), (529, ErrorClass.SERVER),
    ],
)
def test_every_http_status_has_one_class(status: int, expected: ErrorClass) -> None:
    assert classify_error(status=status).error_class is expected


def test_a_429_is_a_quota_an_unclassified_429_or_a_rate_limit_as_the_adapter_confirms() -> None:
    assert classify_error(status=429, quota_exhausted=True).error_class is ErrorClass.QUOTA
    assert classify_error(status=429, unclassified_429=True).error_class is ErrorClass.UNCLASSIFIED_429
    assert classify_error(status=429).error_class is ErrorClass.RATE_LIMIT
    assert classify_error(status=500, unclassified_429=True).error_class is ErrorClass.SERVER


def test_a_wait_stated_in_the_body_is_used_when_no_header_is_sent() -> None:
    assert classify_error(status=429, body_retry_after_s=12.0).retry_after_s == 12.0
    assert classify_error(status=429, headers={"retry-after": "3"}, body_retry_after_s=12.0).retry_after_s == 3.0


def test_a_rejected_model_output_is_malformed_not_a_bad_request() -> None:
    assert classify_error(status=400, model_output_failed=True).error_class is ErrorClass.MALFORMED
    assert classify_error(status=400).error_class is ErrorClass.BAD_REQUEST


@pytest.mark.parametrize("error_class", [ErrorClass.QUOTA, ErrorClass.UNCLASSIFIED_429, ErrorClass.RATE_LIMIT_PAUSED])
def test_a_limit_stop_stops_the_run_and_leaves_the_counters_unchanged(error_class: ErrorClass) -> None:
    counters = RunCounters(retries_used=1, consecutive_errors=1)
    decision = next_action(POLICY, counters, attempt=1, outcome="error", error_class=error_class)
    assert decision.action == "stop_limit" and decision.counters == counters and decision.wait_s == 0.0


@pytest.mark.parametrize("kind", ["timeout", "network", "oversize"])
def test_each_transport_failure_has_its_class(kind: str) -> None:
    assert classify_error(failure=kind).error_class is ErrorClass(kind)


def test_a_local_failure_is_a_bad_request() -> None:
    assert classify_error(local=True).error_class is ErrorClass.BAD_REQUEST


@pytest.mark.parametrize("status", [None, 99, 600, True])
def test_a_status_that_is_not_an_http_status_is_malformed(status: object) -> None:
    assert classify_error(status=status).error_class is ErrorClass.MALFORMED  # type: ignore[arg-type]


def test_a_success_status_and_an_unknown_failure_kind_are_refused() -> None:
    with pytest.raises(ValueError):
        classify_error(status=200)
    with pytest.raises(ValueError):
        classify_error(failure="auth")


def test_the_classes_cover_the_twelve_of_requirement_10() -> None:
    assert {c.value for c in ErrorClass} == {
        "auth", "bad_request", "rate_limit", "quota", "unclassified_429", "rate_limit_paused", "server", "timeout", "network", "refusal", "malformed", "oversize",
    }
    assert {c.value for c in RETRYABLE} == {"timeout", "network", "rate_limit", "server"}


@pytest.mark.parametrize(
    ("value", "expected"),
    [("5", 5.0), (" 2.5 ", 2.5), ("0", 0.0), ("-1", None), ("nan", None), ("inf", None), ("Wed, 21 Oct 2026 07:28:00 GMT", None), ("", None), (None, None)],
)
def test_retry_after_is_read_as_seconds_only(value: str | None, expected: float | None) -> None:
    assert parse_retry_after(value) == expected


def test_headers_are_read_without_regard_to_case() -> None:
    verdict = classify_error(status=529, headers={"Retry-After": "7", "X-Should-Retry": "FALSE"})
    assert verdict.retry_after_s == 7.0 and verdict.no_retry_hint is True
    assert classify_error(status=500, headers={"x-should-retry": "true"}).no_retry_hint is False


# ---------------------------------------------------------------- RetryPolicy


def test_the_policy_takes_its_limits_from_the_plan_and_the_settings() -> None:
    plan = make_plan(max_retries_per_run=7, max_consecutive_errors=4, backoff_seconds=[0.5, 1.5], retry_after_cap_seconds=12.0)
    policy = RetryPolicy.from_plan(plan, make_settings(max_attempts=3))
    assert policy == RetryPolicy(3, 7, 4, (0.5, 1.5), 12.0)
    assert policy.backoff_for(1) == 0.5 and policy.backoff_for(2) == 1.5 and policy.backoff_for(9) == 1.5


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_attempts": 0}, {"max_retries_per_run": -1}, {"max_consecutive_errors": 0}, {"backoff_seconds": ()},
        {"backoff_seconds": (-1.0,)}, {"backoff_seconds": (math.inf,)}, {"retry_after_cap_seconds": -1.0}, {"retry_after_cap_seconds": math.nan},
    ],
)
def test_a_policy_with_out_of_range_limits_is_refused(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {"max_attempts": 2, "max_retries_per_run": 3, "max_consecutive_errors": 3, "backoff_seconds": (1.0,), "retry_after_cap_seconds": 5.0}
    with pytest.raises(ValueError):
        RetryPolicy(**{**base, **kwargs})  # type: ignore[arg-type]


# ---------------------------------------------------------------- next_action


@pytest.mark.parametrize("outcome", ["ok", "invalid", "refused"])
@pytest.mark.parametrize("attempt", [1, 2, 5])
def test_a_received_model_answer_is_never_retried(outcome: str, attempt: int) -> None:
    decision = next_action(POLICY, RunCounters(retries_used=0, consecutive_errors=2), attempt=attempt, outcome=outcome)  # type: ignore[arg-type]
    assert decision.action == "next_case"
    assert decision.counters.consecutive_errors == 0
    assert decision.wait_s == 0.0


@pytest.mark.parametrize("error_class", sorted(RETRYABLE, key=lambda c: c.value))
def test_a_retryable_error_is_retried_once_with_the_first_backoff(error_class: ErrorClass) -> None:
    decision = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=error_class)
    assert decision.action == "retry" and decision.wait_s == 1.0
    assert decision.counters == RunCounters(retries_used=1, consecutive_errors=1)


@pytest.mark.parametrize("error_class", sorted(RETRYABLE, key=lambda c: c.value))
def test_no_second_retry_for_a_case_beyond_max_attempts(error_class: ErrorClass) -> None:
    decision = next_action(POLICY, RunCounters(retries_used=1, consecutive_errors=1), attempt=2, outcome="error", error_class=error_class)
    assert decision.action == "next_case" and "max_attempts" in decision.reason


@pytest.mark.parametrize("error_class", [ErrorClass.AUTH, ErrorClass.BAD_REQUEST])
def test_auth_and_bad_request_stop_the_provider(error_class: ErrorClass) -> None:
    decision = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=error_class)
    assert decision.action == "stop_provider"


@pytest.mark.parametrize("error_class", [ErrorClass.MALFORMED, ErrorClass.OVERSIZE, ErrorClass.REFUSAL])
def test_malformed_oversize_and_refusal_classes_are_not_retried(error_class: ErrorClass) -> None:
    decision = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=error_class)
    assert decision.action == "next_case" and decision.counters.retries_used == 0


def test_the_provider_hint_not_to_retry_is_followed() -> None:
    decision = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=ErrorClass.SERVER, no_retry_hint=True)
    assert decision.action == "next_case" and "not to retry" in decision.reason


def test_the_run_stops_at_max_retries_per_run() -> None:
    decision = next_action(POLICY, RunCounters(retries_used=3, consecutive_errors=0), attempt=1, outcome="error", error_class=ErrorClass.SERVER)
    assert decision.action == "stop_run" and "max_retries_per_run" in decision.reason


def test_the_run_stops_at_max_consecutive_errors_even_without_a_retry() -> None:
    for error_class in (ErrorClass.SERVER, ErrorClass.MALFORMED):
        decision = next_action(POLICY, RunCounters(consecutive_errors=2), attempt=1, outcome="error", error_class=error_class)
        assert decision.action == "stop_run" and "max_consecutive_errors" in decision.reason
    assert next_action(POLICY, RunCounters(consecutive_errors=2), attempt=2, outcome="error", error_class=ErrorClass.TIMEOUT).action == "stop_run"


def test_a_received_answer_resets_the_consecutive_counter() -> None:
    counters = RunCounters(consecutive_errors=2)
    counters = next_action(POLICY, counters, attempt=1, outcome="invalid").counters
    assert next_action(POLICY, counters, attempt=1, outcome="error", error_class=ErrorClass.SERVER).action == "retry"


def test_retry_after_is_honoured_up_to_the_cap() -> None:
    decision = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=ErrorClass.RATE_LIMIT, retry_after_s=10.0)
    assert decision.action == "retry" and decision.wait_s == 10.0
    short = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=ErrorClass.RATE_LIMIT, retry_after_s=0.2)
    assert short.wait_s == 1.0  # the fixed backoff is the floor


def test_retry_after_at_the_cap_is_allowed_and_above_it_pauses_without_an_early_retry() -> None:
    at_cap = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=ErrorClass.RATE_LIMIT, retry_after_s=30.0)
    assert at_cap.action == "retry" and at_cap.wait_s == 30.0
    above = next_action(POLICY, RunCounters(), attempt=1, outcome="error", error_class=ErrorClass.RATE_LIMIT, retry_after_s=30.01)
    assert above.action == "stop_limit" and "cap" in above.reason and above.wait_s == 0.0
    assert POLICY.is_limit_stop(ErrorClass.RATE_LIMIT, 30.01) and not POLICY.is_limit_stop(ErrorClass.RATE_LIMIT, 30.0)
    assert not POLICY.is_limit_stop(ErrorClass.SERVER, 99.0)


def test_the_backoff_schedule_is_fixed_by_attempt_number() -> None:
    wide = RetryPolicy(5, 9, 9, (1.0, 2.0, 4.0), 30.0)
    waits = [next_action(wide, RunCounters(), attempt=n, outcome="error", error_class=ErrorClass.NETWORK).wait_s for n in (1, 2, 3, 4)]
    assert waits == [1.0, 2.0, 4.0, 4.0]


def test_bad_arguments_are_refused() -> None:
    with pytest.raises(ValueError):
        next_action(POLICY, RunCounters(), attempt=0, outcome="ok")
    with pytest.raises(ValueError):
        next_action(POLICY, RunCounters(), attempt=1, outcome="error")


# ---------------------------------------------------------------- properties (P10, P18)


_CLASSES = st.sampled_from(sorted(ErrorClass, key=lambda c: c.value))
_OUTCOMES = st.one_of(
    st.tuples(st.sampled_from(["ok", "invalid", "refused"]), st.none()),
    st.tuples(st.just("error"), _CLASSES),
)


@given(
    steps=st.lists(st.tuples(_OUTCOMES, st.floats(min_value=0, max_value=60, allow_nan=False) | st.none()), max_size=60),
    attempts=st.integers(min_value=1, max_value=4),
    max_retries=st.integers(min_value=0, max_value=6),
    max_consecutive=st.integers(min_value=1, max_value=5),
)
def test_a_run_never_exceeds_its_limits_and_never_retries_an_answer(
    steps: list[tuple[tuple[str, ErrorClass | None], float | None]], attempts: int, max_retries: int, max_consecutive: int
) -> None:
    policy = RetryPolicy(attempts, max_retries, max_consecutive, (0.5, 1.0), 30.0)
    counters = RunCounters()
    attempt = 1
    retries = 0
    consecutive = 0
    for (outcome, error_class), retry_after in steps:
        decision = next_action(policy, counters, attempt=attempt, outcome=outcome, error_class=error_class, retry_after_s=retry_after)  # type: ignore[arg-type]
        if decision.action == "stop_limit":
            assert error_class in LIMIT_STOPS or (error_class is ErrorClass.RATE_LIMIT and retry_after is not None and retry_after > 30.0)
            assert decision.counters == counters
            break
        counters = decision.counters
        consecutive = 0 if outcome != "error" else consecutive + 1
        if outcome != "error":
            assert decision.action == "next_case"
        if decision.action == "retry":
            assert outcome == "error" and error_class in RETRYABLE
            assert attempt < attempts
            retries += 1
            assert decision.wait_s <= max(0.5, 1.0, 30.0)
            attempt += 1
        else:
            attempt = 1
        assert counters.retries_used == retries <= max_retries
        assert counters.consecutive_errors == consecutive
        if decision.action == "stop_run" or decision.action == "stop_provider":
            break
        assert consecutive < max_consecutive
