"""Token estimate and maximum cost (Requirement 9, criteria 3 and 5)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.model_answers.budget import (
    BUCKETS,
    ESTIMATE_METHOD,
    BudgetError,
    bucket_for_attempt,
    estimate_tokens,
    max_cost,
)
from annotation_autopsy.model_answers.config import PriceRecord


def _price(inp: float = 0.5, out: float = 2.0) -> PriceRecord:
    return PriceRecord(
        provider="openai",
        model_id="synthetic-model",
        input_usd_per_million_tokens=inp,
        output_usd_per_million_tokens=out,
        context_window_tokens=100_000,
        source_url="https://example.invalid/pricing",
        checked_on="2026-01-01",
    )


# Fixed reference counts: an English-like token count of one token per 4 bytes, and the worst
# common case of one token per byte for text in other scripts and for symbols.
@pytest.mark.parametrize(
    ("text", "reference_tokens"),
    [
        ("a" * 400, 100),
        ("The quick brown fox jumps over the lazy dog. " * 20, 20 * 10),
        ("", 0),
        ("é" * 300, 300),
        ("日本語のテキスト" * 20, 160),
        ("😀" * 50, 50 * 2),
        ("x" * 50, 50),
    ],
)
def test_estimate_is_never_below_the_reference_count(text: str, reference_tokens: int) -> None:
    assert estimate_tokens(text) >= reference_tokens


@settings(max_examples=100, deadline=None)
@given(st.text(max_size=400))
def test_estimate_is_at_least_the_ascii_four_byte_rule_for_any_text(text: str) -> None:
    assert estimate_tokens(text) >= len(text.encode("utf-8")) // 4


def test_estimate_grows_with_length_and_is_an_int() -> None:
    sizes = [estimate_tokens("a" * n) for n in (0, 1, 10, 1000)]
    assert sizes == sorted(sizes) and all(isinstance(s, int) for s in sizes)
    assert sizes[0] > 0  # the framing overhead


def test_method_and_safety_factor_are_recorded() -> None:
    assert ESTIMATE_METHOD["safety_factor"] == 1.25 and ESTIMATE_METHOD["method"] == "utf8-bytes-bound-v1"


def test_max_cost_formula() -> None:
    cost = max_cost(1_000_000, 500_000, _price(0.5, 2.0))
    assert cost == pytest.approx(0.5 + 1.0)
    assert max_cost(0, 0, _price()) == 0.0


def test_max_cost_with_a_free_price() -> None:
    assert max_cost(10, 10, _price(0.0, 0.0)) == 0.0


@pytest.mark.parametrize("args", [(-1, 10), (10, -1)])
def test_max_cost_refuses_negative_tokens(args: tuple[int, int]) -> None:
    with pytest.raises(BudgetError):
        max_cost(*args, _price())


@settings(max_examples=100, deadline=None)
@given(
    st.integers(0, 10**6),
    st.integers(0, 10**5),
    st.floats(0, 100, allow_nan=False),
    st.floats(0, 100, allow_nan=False),
)
def test_max_cost_is_monotone_and_not_negative(tokens: int, out: int, p_in: float, p_out: float) -> None:
    price = _price(p_in, p_out)
    base = max_cost(tokens, out, price)
    assert base >= 0
    assert max_cost(tokens + 1, out, price) >= base
    assert max_cost(tokens, out + 1, price) >= base


def test_first_attempt_uses_the_planned_bucket_and_a_retry_the_contingency_bucket() -> None:
    assert bucket_for_attempt(1) == "planned"
    assert bucket_for_attempt(2) == bucket_for_attempt(5) == "contingency"
    assert set(BUCKETS) == {"planned", "contingency"}
    with pytest.raises(BudgetError):
        bucket_for_attempt(0)
