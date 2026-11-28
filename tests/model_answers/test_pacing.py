"""Token-aware pacing (Requirement 10, criterion 14). A fake clock and a fake sleep; nothing waits for real."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from annotation_autopsy.model_answers.config import Pacing
from annotation_autopsy.model_answers.pacing import WINDOW_S, Pacer
from tests.model_answers.provider_support import make_plan


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _pacer(rpm: int = 30, tpm: int = 8000) -> tuple[Pacer, FakeClock]:
    clock = FakeClock()
    return Pacer(Pacing(requests_per_minute=rpm, tokens_per_minute=tpm), clock, clock.sleep), clock


def test_requests_within_both_limits_do_not_wait() -> None:
    pacer, clock = _pacer()
    for _ in range(3):
        assert pacer.wait_before(2000) == 0.0
    assert clock.slept == []


def test_the_token_limit_binds_before_the_request_limit() -> None:
    pacer, clock = _pacer(rpm=30, tpm=8000)
    for _ in range(4):
        pacer.wait_before(2000)
    assert clock.slept == []
    waited = pacer.wait_before(2000)  # 10,000 tokens would be in one minute
    assert waited == pytest.approx(WINDOW_S)
    assert clock.now == pytest.approx(WINDOW_S)


def test_the_request_limit_is_kept_with_small_requests() -> None:
    pacer, clock = _pacer(rpm=2, tpm=1_000_000)
    pacer.wait_before(10)
    clock.now = 5.0
    pacer.wait_before(10)
    assert pacer.wait_before(10) == pytest.approx(WINDOW_S - 5.0)  # the first request leaves the window at 60 s


def test_reported_usage_replaces_the_estimate() -> None:
    pacer, clock = _pacer(rpm=30, tpm=8000)
    for _ in range(4):
        pacer.wait_before(2000)  # a conservative estimate that includes the full output limit
        pacer.reconcile(700, 250)  # what the provider reported
    assert pacer.wait_before(2000) == 0.0 and clock.slept == []


def test_missing_usage_keeps_the_estimate() -> None:
    pacer, _ = _pacer(rpm=30, tpm=4000)
    pacer.wait_before(2000)
    pacer.reconcile(None, 250)
    pacer.wait_before(1000)
    assert pacer.wait_before(1500) == pytest.approx(WINDOW_S)


def test_a_request_larger_than_the_minute_allowance_waits_for_an_empty_window() -> None:
    pacer, clock = _pacer(rpm=30, tpm=1000)
    pacer.wait_before(500)
    clock.now = 10.0
    assert pacer.wait_before(5000) == pytest.approx(WINDOW_S - 10.0)


@given(st.lists(st.tuples(st.integers(0, 3000), st.floats(0, 20)), min_size=1, max_size=40))
def test_no_sixty_second_window_ever_exceeds_either_limit(steps: list[tuple[int, float]]) -> None:
    rpm, tpm = 5, 6000
    pacer, clock = _pacer(rpm=rpm, tpm=tpm)
    sent: list[tuple[float, int]] = []
    for tokens, gap in steps:
        clock.now += gap
        pacer.wait_before(tokens)
        sent.append((clock.now, min(tokens, tpm)))
        window = [t for at, t in sent if clock.now - at < WINDOW_S - 1e-6]
        assert len(window) <= rpm and sum(window) <= tpm


def test_the_plan_takes_pacing_entries_and_refuses_bad_limits() -> None:
    plan = make_plan(pacing={"groq": {"requests_per_minute": 30, "tokens_per_minute": 8000}})
    assert plan.pacing["groq"].tokens_per_minute == 8000
    assert make_plan().pacing == {}
    for bad in ({"requests_per_minute": 0, "tokens_per_minute": 1}, {"requests_per_minute": 1}, {"requests_per_minute": 1, "tokens_per_minute": 1, "x": 1}):
        with pytest.raises(ValidationError):
            make_plan(pacing={"groq": bad})


def test_a_sleep_that_returns_early_never_lets_a_request_in_early() -> None:
    times = iter([0.0, 0.0, 0.0, 1.0, 1.0])
    slept: list[float] = []
    pacer = Pacer(Pacing(requests_per_minute=1, tokens_per_minute=10_000), lambda: next(times), slept.append)
    pacer.wait_before(10)
    assert pacer.wait_before(10) == pytest.approx(WINDOW_S) and slept == [pytest.approx(WINDOW_S)]
    assert pacer.wait_before(10) == pytest.approx(2 * WINDOW_S - 1.0)  # the second request counts from 60 s, not from 1 s


@pytest.mark.parametrize("provider", ["groq", "google"])
def test_a_plan_with_settings_for_a_paced_provider_and_no_pacing_entry_is_refused(provider: str) -> None:
    settings = make_plan().settings["openai"]
    with pytest.raises(ValidationError, match="without a pacing entry"):
        make_plan(settings={provider: settings})
    with pytest.raises(ValidationError):
        make_plan(settings={provider: settings}, pacing={provider: {"requests_per_minute": 0, "tokens_per_minute": 8000}})
    plan = make_plan(settings={provider: settings}, pacing={provider: {"requests_per_minute": 30, "tokens_per_minute": 8000}})
    assert plan.pacing[provider].requests_per_minute == 30


def test_the_engine_counts_reported_input_and_output_tokens_once() -> None:
    pacer, clock = _pacer(rpm=30, tpm=100)
    pacer.wait_before(90)
    pacer.reconcile(11, 22)  # Groq: completion_tokens 22 already holds 7 reasoning tokens
    assert pacer.wait_before(67) == 0.0  # 33 + 67 = 100 fits; counting reasoning again (40 + 67) would not
    assert clock.slept == []
