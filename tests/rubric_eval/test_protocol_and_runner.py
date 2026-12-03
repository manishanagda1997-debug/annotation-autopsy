"""Model protocol, failure classification, cache key, budget gates and the runner, with fake providers only (Requirements 6 and 7)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.model_answers.budget import AttemptKey, Ledger
from annotation_autopsy.model_answers.providers.base import TransportFailure
from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, refusal_response, success_response
from annotation_autopsy.rubric_eval.items import DIMENSIONS, Item, ItemsFile
from annotation_autopsy.rubric_eval.protocol import (
    FAILURE_CATEGORIES,
    SYSTEM_TEXT,
    ModelEntry,
    ModelProtocol,
    answer_schema,
    schema_sha256,
    system_sha256,
    user_text,
    validate_answer,
    wrapper_sha256,
)
from annotation_autopsy.rubric_eval.runner import (
    RunContext,
    RunRefused,
    cache_key,
    estimate,
    gate_problem,
    run_model,
)
from tests.rubric_eval.test_items import item_data, items_file_data

GUIDELINE = "# synthetic guideline\n"


def good_answer() -> dict[str, Any]:
    labels = {d: "No issue" for d in DIMENSIONS}
    return {"labels": {"A": labels, "B": dict(labels)}, "ratings": {"A": 4, "B": 3}, "preference": "A slightly better",
            "justification": "Synthetic reason one. Synthetic reason two."}


def entry(**changes: Any) -> ModelEntry:
    data: dict[str, Any] = {"name": "fake-model", "provider": "openai", "model_id": "fake-model-1", "endpoint": "https://fake-provider.invalid/v1",
                            "api_version": None, "temperature": None, "max_output_tokens": 800, "reasoning_setting": "provider_default",
                            "input_usd_per_million_tokens": 5.0, "output_usd_per_million_tokens": 25.0,
                            "price_source_url": "https://fake-provider.invalid/prices", "price_checked_on": "2026-12-03", "paid": True,
                            "pause_s": 0.0, "notes": "synthetic"}
    data.update(changes)
    return ModelEntry.model_validate(data)


def protocol(model: ModelEntry) -> ModelProtocol:
    return ModelProtocol(schema_version=1, kind="rubric_model_protocol", guideline_sha256="0" * 64, items_sha256="1" * 64,
                         system_sha256=system_sha256(), wrapper_sha256=wrapper_sha256(), schema_sha256=schema_sha256(),
                         run_date="2026-12-03", ceiling_usd=3.0, stage9_reserve_usd=4.0, models=[model])


def items(n: int = 3) -> list[Item]:
    return ItemsFile.model_validate(items_file_data()).items[:n]


def context(tmp_path: Path, transport: FakeTransport, model: ModelEntry | None = None, sleeps: list[float] | None = None) -> RunContext:
    model = model or entry()
    waits = sleeps if sleeps is not None else []
    return RunContext(entry=model, protocol=protocol(model), guideline=GUIDELINE, provider=FakeProvider(), transport=transport,
                      api_key="synthetic-key", ledger=Ledger(tmp_path / "ledger.jsonl"), run_folder=tmp_path / "run", clock=lambda: 0.0,
                      sleep=waits.append)


@pytest.mark.parametrize(("text", "finish", "category"), [
    (None, "stop", "empty"), ("  ", "stop", "empty"), ('{"labels": {}', "length", "truncated"), ("not json", "stop", "invalid_json"),
    ("[1]", "stop", "invalid_json"), ('{"labels": {}}', "stop", "missing_field"),
])
def test_validate_answer_categories(text: str | None, finish: str, category: str) -> None:
    assert validate_answer(text, finish) == (None, category)


def test_unsupported_label_and_bad_justification_are_classified() -> None:
    bad = good_answer()
    bad["labels"]["A"]["safety"] = "Severe"
    assert validate_answer(json.dumps(bad), "stop") == (None, "unsupported_label")
    short = good_answer()
    short["justification"] = "Only one sentence."
    assert validate_answer(json.dumps(short), "stop") == (None, "unsupported_label")
    assert validate_answer(json.dumps(good_answer()), "stop")[1] is None


def test_every_failure_category_is_reachable_in_tests() -> None:
    assert set(FAILURE_CATEGORIES) == {"invalid_json", "missing_field", "unsupported_label", "truncated", "provider_timeout", "empty",
                                       "refusal", "non_evaluation"}


def test_prompt_holds_guideline_item_and_wrapper_and_no_hidden_material() -> None:
    from annotation_autopsy.rubric_eval.items import render_item
    item = items(1)[0]
    text = user_text(GUIDELINE, render_item(item))
    assert "synthetic guideline" in text and render_item(item).strip() in text and "Steps, as in the guideline" in text
    for word in ("design key", "stronger", "planted", "expected", "repeat", "Annotator"):
        assert word.lower() not in (text + SYSTEM_TEXT).lower()
    assert answer_schema()["required"] == ["labels", "ratings", "preference", "justification"]


@pytest.mark.parametrize("change", ["model", "system", "user", "guideline", "item", "settings"])
def test_cache_key_changes_when_any_single_input_changes(change: str) -> None:
    item = Item.model_validate(item_data())
    base = cache_key(entry(), "s", "u", "g", item)
    other = {
        "model": lambda: cache_key(entry(model_id="fake-model-2"), "s", "u", "g", item),
        "system": lambda: cache_key(entry(), "s2", "u", "g", item),
        "user": lambda: cache_key(entry(), "s", "u2", "g", item),
        "guideline": lambda: cache_key(entry(), "s", "u", "g2", item),
        "item": lambda: cache_key(entry(), "s", "u", "g", Item.model_validate(item_data(prompt="synthetic other prompt"))),
        "settings": lambda: cache_key(entry(max_output_tokens=801), "s", "u", "g", item),
    }[change]()
    assert other != base


def test_valid_run_records_one_attempt_per_item_and_charges_the_ledger(tmp_path: Path) -> None:
    transport = FakeTransport([success_response(good_answer()) for _ in range(3)])
    summary = run_model(context(tmp_path, transport), items())
    assert summary["valid_items"] == 3 and summary["attempts"] == 3 and summary["retries"] == 0
    assert summary["cost_usd"] > 0 and transport.remaining == 0
    assert sorted(p.name for p in (tmp_path / "run" / "attempts").iterdir()) == ["i01-attempt1.json", "i02-attempt1.json", "i03-attempt1.json"]
    assert "Synthetic reason" not in json.dumps(summary)


def test_failure_is_retried_once_and_both_attempts_are_kept(tmp_path: Path) -> None:
    transport = FakeTransport([success_response("not json"), success_response(good_answer())])
    summary = run_model(context(tmp_path, transport), items(1))
    assert summary["valid_items"] == 1 and summary["retries"] == 1 and summary["failure_categories"] == {"invalid_json": 1}
    first = json.loads((tmp_path / "run" / "attempts" / "i01-attempt1.json").read_text())
    assert first["category"] == "invalid_json" and first["answer"] is None
    assert len(first["request_sha256"]) == 64 and len(first["response_sha256"]) == 64 and first["request"]["user"]


def test_two_failures_leave_the_item_invalid_and_a_refusal_is_its_own_category(tmp_path: Path) -> None:
    transport = FakeTransport([refusal_response(), TransportFailure("timeout", "synthetic timeout")])
    summary = run_model(context(tmp_path, transport), items(1))
    assert summary["valid_items"] == 0 and summary["invalid_items"] == ["i01"]
    assert summary["failure_categories"] == {"provider_timeout": 1, "refusal": 1}
    assert summary["provider_errors"] == {"refusal": 1, "timeout": 1}


def test_cache_reuses_a_valid_answer_without_a_new_call(tmp_path: Path) -> None:
    first = FakeTransport([success_response(good_answer())])
    run_model(context(tmp_path, first), items(1))
    (tmp_path / "run" / "attempts" / "i01-attempt1.json").rename(tmp_path / "first.json")
    second = FakeTransport([])
    summary = run_model(context(tmp_path, second), items(1))
    assert summary["from_cache"] == 1 and summary["cost_usd"] == 0.0


def test_gates_refuse_past_the_study_ceiling_and_into_the_stage9_reserve(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "ledger.jsonl")
    assert gate_problem(ledger, 2.9) is None
    assert "study ceiling" in (gate_problem(ledger, 3.1) or "")
    ledger.reserve("planned", AttemptKey("groq-dices350-safety_rating-001", "x", 1), "groq", 3.5)
    ledger.record_actual(AttemptKey("groq-dices350-safety_rating-001", "x", 1), 3.5)
    assert "Stage 9" in (gate_problem(ledger, 2.6) or "")


def test_run_stops_before_a_call_that_breaks_a_gate(tmp_path: Path) -> None:
    pricey = entry(input_usd_per_million_tokens=500000.0)
    with pytest.raises(RunRefused, match="study ceiling"):
        run_model(context(tmp_path, FakeTransport([]), pricey), items(1))


def test_estimate_gives_one_attempt_and_maximum_spend() -> None:
    result = estimate(entry(), items(), GUIDELINE)
    assert result["maximum_usd"] == pytest.approx(2 * result["one_attempt_usd"], abs=2e-6) and result["one_attempt_usd"] > 0


def test_pause_is_kept_between_requests_and_a_429_waits_before_its_retry(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.providers.fake import http_error
    sleeps: list[float] = []
    transport = FakeTransport([http_error(429, retry_after="40"), success_response(good_answer()), success_response(good_answer())])
    summary = run_model(context(tmp_path, transport, entry(pause_s=5.0), sleeps), items(2))
    assert summary["valid_items"] == 2 and summary["provider_errors"] == {"rate_limit": 1}
    assert sleeps == [40.0, 5.0, 5.0]


def test_a_quota_stop_ends_the_run_and_the_item_stays_open(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.providers.fake import http_error
    with pytest.raises(RunRefused, match="limit stop"):
        run_model(context(tmp_path, FakeTransport([http_error(429, quota=True)])), items(1))
    assert [p.name for p in (tmp_path / "run" / "attempts").iterdir()] == ["i01-attempt1.json"]


@pytest.mark.parametrize("retry_after", [None, "abc", "301"])
def test_a_429_without_a_usable_retry_after_stops_instead_of_retrying(tmp_path: Path, retry_after: str | None) -> None:
    from annotation_autopsy.model_answers.providers.fake import http_error
    sleeps: list[float] = []
    transport = FakeTransport([http_error(429, retry_after=retry_after)])
    with pytest.raises(RunRefused, match="limit"):
        run_model(context(tmp_path, transport, sleeps=sleeps), items(1))
    assert sleeps == [] and transport.remaining == 0
    assert [p.name for p in (tmp_path / "run" / "attempts").iterdir()] == ["i01-attempt1.json"]


def test_a_second_failure_after_a_429_is_not_retried_again(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.providers.fake import http_error
    transport = FakeTransport([http_error(429, retry_after="35"), success_response("not json")])
    summary = run_model(context(tmp_path, transport), items(1))
    assert summary["invalid_items"] == ["i01"] and summary["attempts"] == 2 and transport.remaining == 0


@pytest.mark.parametrize(("text", "count"), [
    ("Response A cites section 3.8 correctly. Response B misses it.", 2),
    ("The total is 12.90 pounds. Both say so. Only A checks it.", 3),
    ("A is better, e.g. it checks the status. B retries blindly.", 2),
    ("One sentence only.", 1),
    ("First point. Second point. Third point. Fourth point. Fifth point.", 5),
    ("No final stop. Still counts as two", 2),
    ("B says \"done.\" A checks the log first.", 2),
    ("A is better (it checks the log). (B does not.) Both reply.", 3),
    ("Is A right? Yes! B is wrong.", 3),
    ("A uses tool_call v2.1 correctly.  B uses 3.10 and fails.", 2),
])
def test_amended_sentence_count_ignores_numbers_and_abbreviations(text: str, count: int) -> None:
    from annotation_autopsy.rubric_eval.protocol import count_sentences
    assert count_sentences(text) == count


def test_amended_recheck_uses_the_first_passing_attempt_without_changing_records() -> None:
    from annotation_autopsy.rubric_eval.runner import amended_final
    good = good_answer()
    good["justification"] = "Response A follows section 3.8 and 3.10. Response B does not."
    first = {"attempt": 1, "answer": None, "category": "unsupported_label", "answer_text": json.dumps(good), "finish_reason": "stop"}
    second = {"attempt": 2, "answer": good_answer(), "category": None, "answer_text": json.dumps(good_answer()), "finish_reason": "stop"}
    snapshot = json.dumps([first, second], sort_keys=True)
    answer, category, used, newly = amended_final([second, first])
    assert answer == good and category is None and used is first and newly is True
    assert json.dumps([first, second], sort_keys=True) == snapshot
    refusal = {"attempt": 1, "answer": None, "category": "refusal", "answer_text": json.dumps(good), "error_class": "refusal"}
    assert amended_final([refusal])[:2] == (None, "refusal")
    too_long = good_answer()
    too_long["justification"] = "One. Two. Three. Four. Five."
    bad = {"attempt": 1, "answer": None, "category": "unsupported_label", "answer_text": json.dumps(too_long), "finish_reason": "stop"}
    assert amended_final([bad])[:2] == (None, "unsupported_label")
