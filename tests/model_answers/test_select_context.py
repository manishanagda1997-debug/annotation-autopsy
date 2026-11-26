"""Context-window exclusion (Requirement 6, criterion 4)."""

from __future__ import annotations

import pytest

from annotation_autopsy.model_answers.budget import BudgetError, estimate_tokens
from annotation_autopsy.model_answers.config import PriceRecord
from annotation_autopsy.model_answers.context_window import context_exclusions
from annotation_autopsy.model_answers.select import build_manifest, select_cases

MODELS = {"anthropic": "m-a", "google": "m-g", "openai": "m-o"}
OUT = {"anthropic": 100, "google": 100, "openai": 100}


def _prices(windows: dict[str, int]) -> list[PriceRecord]:
    return [
        PriceRecord(
            provider=p,  # type: ignore[arg-type]
            model_id=MODELS[p],
            input_usd_per_million_tokens=1.0,
            output_usd_per_million_tokens=1.0,
            context_window_tokens=w,
            source_url="https://example.invalid/p",
            checked_on="2026-01-01",
        )
        for p, w in windows.items()
    ]


def _text_for(tokens: int) -> str:
    """A text whose estimate is at most ``tokens`` (two bytes per estimated token, safety factor 1.25)."""
    text = "a" * max(0, int((tokens - 64) * 2 / 1.25) - 2)
    assert estimate_tokens(text) <= tokens
    return text


def test_a_prompt_over_the_smallest_window_is_excluded_and_listed() -> None:
    prices = _prices({"anthropic": 1000, "google": 600, "openai": 1000})
    prompts = {"c-fits": _text_for(400), "c-big": _text_for(900), "c-edge": _text_for(480)}
    result = context_exclusions(prompts, MODELS, prices, OUT)
    assert result.case_keys == ("c-big",) and result.count == 1
    assert result.per_provider == {"anthropic": 0, "google": 1, "openai": 0}


def test_the_output_limit_counts_toward_the_window() -> None:
    prices = _prices({"anthropic": 1000, "google": 1000, "openai": 1000})
    prompts = {"c-1": _text_for(850), "c-2": _text_for(950)}
    assert context_exclusions(prompts, MODELS, prices, OUT).case_keys == ("c-2",)
    assert context_exclusions(prompts, MODELS, prices, {p: 0 for p in OUT}).case_keys == ()


def test_the_list_is_sorted_and_counted_per_provider() -> None:
    prices = _prices({"anthropic": 300, "google": 1000, "openai": 300})
    prompts = {"z": _text_for(900), "a": _text_for(800), "m": _text_for(100)}
    result = context_exclusions(prompts, MODELS, prices, OUT)
    assert result.case_keys == ("a", "z")
    assert result.per_provider == {"anthropic": 2, "google": 0, "openai": 2}


def test_nothing_excluded_gives_an_empty_result() -> None:
    result = context_exclusions({"a": "short"}, MODELS, _prices(dict.fromkeys(MODELS, 5000)), OUT)
    assert result.count == 0 and result.case_keys == ()


def test_a_missing_price_or_output_limit_is_refused() -> None:
    prices = _prices({"anthropic": 1000, "google": 1000})
    with pytest.raises(BudgetError):
        context_exclusions({"a": "x"}, MODELS, prices, OUT)
    with pytest.raises(BudgetError):
        context_exclusions({"a": "x"}, MODELS, _prices(dict.fromkeys(MODELS, 1000)), {"anthropic": 1})


def test_exclusions_feed_the_selection_and_the_manifest_records_them() -> None:
    prices = _prices(dict.fromkeys(MODELS, 1000))
    prompts = {f"c{i}": _text_for(100 if i % 2 else 990) for i in range(10)}
    result = context_exclusions(prompts, MODELS, prices, OUT)
    selection = select_cases(prompts, dataset_id="d", task_type="emotion_labels", seed=1, maximum=100, excluded=result.case_keys)
    assert set(selection.excluded) == {"c0", "c2", "c4", "c6", "c8"}
    assert set(selection.case_keys) == {"c1", "c3", "c5", "c7", "c9"}
    manifest = build_manifest(selection, source_kind="id_list", source_sha256="0" * 64)
    assert manifest["exclusions"]["count"] == 5 and manifest["exclusions"]["case_keys"] == list(selection.excluded)
