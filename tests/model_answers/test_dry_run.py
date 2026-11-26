"""Dry_Run on synthetic manifests and synthetic prices (Requirement 9, criteria 3 and 4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.budget import BudgetError, estimate_tokens, max_cost
from annotation_autopsy.model_answers.config import PriceRecord
from annotation_autopsy.model_answers.context_window import load_prices, prompt_text
from annotation_autopsy.model_answers.dry_run import run_dry_run, summary_bytes, write_summary
from annotation_autopsy.model_answers.requests.render import RenderedPrompt

PROVIDERS = ("anthropic", "google", "openai")
MODELS = {p: f"synthetic-{p}" for p in PROVIDERS}


def _price(provider: str, inp: float, out: float, window: int = 100_000) -> PriceRecord:
    return PriceRecord(
        provider=provider,  # type: ignore[arg-type]
        model_id=MODELS[provider],
        input_usd_per_million_tokens=inp,
        output_usd_per_million_tokens=out,
        context_window_tokens=window,
        source_url="https://example.invalid/pricing",
        checked_on="2026-01-01",
    )


PRICES = [_price("anthropic", 1.0, 5.0), _price("google", 0.1, 0.4), _price("openai", 0.15, 0.6)]
LIMITS = {(p, t): 300 for p in PROVIDERS for t in ("emotion_labels", "survey_answers")}


def _manifest(dataset: str, task: str, n: int) -> dict:
    return {"dataset_id": dataset, "task_type": task, "case_keys": [f"{dataset}-{i:03d}" for i in range(n)]}


def _render(dataset: str, task: str, key: str) -> RenderedPrompt:
    length = 10 * (int(key.rsplit("-", 1)[1]) + 1)
    return RenderedPrompt("system text", "u" * length, "schema text", "0" * 64)


MANIFESTS = [_manifest("goemotions", "emotion_labels", 12), _manifest("mhs", "survey_answers", 4)]


def _report(**kw):
    args = {"manifests": MANIFESTS, "render": _render, "models": MODELS, "prices": PRICES, "output_limits": LIMITS}
    args.update(kw)
    return run_dry_run(**args)


def test_rows_per_provider_dataset_and_task_type() -> None:
    report = _report()
    keys = [(r["provider"], r["dataset_id"], r["task_type"]) for r in report["rows"]]
    assert keys == sorted(keys) and len(keys) == 6
    assert {r["requests"] for r in report["rows"] if r["dataset_id"] == "goemotions"} == {12}
    assert {r["requests"] for r in report["rows"] if r["dataset_id"] == "mhs"} == {4}
    assert report["totals"]["planned_requests"] == 3 * 16


def test_cost_is_input_tokens_times_input_price_plus_output_limit_times_output_price() -> None:
    row = next(r for r in _report()["rows"] if r["provider"] == "anthropic" and r["dataset_id"] == "mhs")
    tokens = [estimate_tokens(prompt_text(_render("mhs", "survey_answers", f"mhs-{i:03d}"))) for i in range(4)]
    assert row["estimated_input_tokens"] == sum(tokens)
    assert row["max_output_tokens"] == 4 * 300
    expected = sum(max_cost(t, 300, PRICES[0]) for t in tokens)
    assert row["max_cost_usd"] == pytest.approx(expected, abs=1e-6)


def test_total_is_shown_against_both_limits() -> None:
    totals = _report()["totals"]
    assert totals["within_planned_budget"] and totals["within_hard_cap"]
    assert totals["planned_budget_margin_usd"] == pytest.approx(8.0 - totals["max_cost_usd"], abs=1e-6)
    assert totals["hard_cap_margin_usd"] == pytest.approx(10.0 - totals["max_cost_usd"], abs=1e-6)


def test_a_total_between_the_planned_budget_and_the_hard_cap() -> None:
    report = _report(output_limits={k: 2_000_000 for k in LIMITS})  # large output limits make a large cost
    totals = report["totals"]
    assert totals["max_cost_usd"] > 10.0
    assert not totals["within_planned_budget"] and not totals["within_hard_cap"]
    middle = _report(planned_budget=0.001, hard_cap=1000.0, contingency_reserve=0.0)["totals"]
    assert not middle["within_planned_budget"] and middle["within_hard_cap"]


def test_limits_are_recorded() -> None:
    report = _report()
    assert report["limits_usd"] == {"hard_cap": 10.0, "planned_budget": 8.0, "contingency_reserve": 2.0}
    assert report["estimate_method"]["safety_factor"] == 1.25


def test_longest_prompts_are_listed_longest_first() -> None:
    report = _report(longest=3)
    longest = report["longest_prompts"]
    assert [p["case_key"] for p in longest] == ["goemotions-011", "goemotions-010", "goemotions-009"]
    assert [p["estimated_input_tokens"] for p in longest] == sorted((p["estimated_input_tokens"] for p in longest), reverse=True)
    assert len(_report()["longest_prompts"]) == 10


def test_a_model_without_a_price_record_is_refused() -> None:
    with pytest.raises(BudgetError):
        _report(prices=PRICES[:2])


def test_a_missing_output_limit_is_refused() -> None:
    limits = {k: v for k, v in LIMITS.items() if k != ("google", "survey_answers")}
    with pytest.raises(BudgetError):
        _report(output_limits=limits)


def test_an_uncapped_output_limit_is_refused() -> None:
    with pytest.raises(BudgetError):
        _report(output_limits={**LIMITS, ("openai", "emotion_labels"): 0})


def test_a_manifest_without_case_keys_is_refused() -> None:
    with pytest.raises(BudgetError):
        _report(manifests=[{"dataset_id": "x", "task_type": "emotion_labels"}])


def test_the_report_is_deterministic_and_holds_no_prompt_text() -> None:
    first, second = summary_bytes(_report()), summary_bytes(_report())
    assert first == second
    assert b"system text" not in first and b"uuuu" not in first


def test_write_summary_writes_only_the_path_it_is_given(tmp_path: Path) -> None:
    target = tmp_path / "out" / "summary.json"
    assert write_summary(_report(), target) == target
    assert json.loads(target.read_text(encoding="utf-8"))["report_version"] == "dry-run-v1"
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == ["summary.json"]


def test_load_prices_reads_a_synthetic_file_and_rejects_a_bad_one(tmp_path: Path) -> None:
    good = tmp_path / "prices.json"
    good.write_text(json.dumps({"prices": [p.model_dump() for p in PRICES]}), encoding="utf-8")
    assert load_prices(good) == PRICES
    for body in ('{"prices": {}}', '{"prices": [], "x": 1}', "[]", '{"prices": [{"provider": "openai"}]}'):
        bad = tmp_path / "bad.json"
        bad.write_text(body, encoding="utf-8")
        with pytest.raises((BudgetError, ValueError)):
            load_prices(bad)
