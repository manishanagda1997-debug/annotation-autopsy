"""The judgement step with the Stage 4 fake provider: retries, Engine_Failure, cache, transport retries, waits and budget
gates (stage 9 task 5). No network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.engine.config import Configuration
from annotation_autopsy.engine.judge import (
    EngineContext, RunStopped, call_for, gate_problem, judge_case, maximum_spend, remaining_requests,
)
from annotation_autopsy.engine.records import CaseRecord, RecordExists, write_new
from annotation_autopsy.engine.relations import Relations
from annotation_autopsy.model_answers.budget import AttemptKey, Ledger
from annotation_autopsy.model_answers.config import PriceRecord
from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, http_error, success_response
from tests.engine.synthetic import guideline, relations_data
from tests.engine.test_checks import case_item, j, quote

G = guideline()
R = Relations.model_validate(relations_data(G))
CANDIDATES = sorted(G.clauses, key=lambda c: G.clauses[c].line_start)
GOOD = j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")])
BAD = j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason", "not in the rule text")])


def configuration(limit: int = 3) -> Configuration:
    return Configuration(provider="fake", model_id="fake-model-1", prompt_version="p1", temperature=0.0, max_output_tokens=1200,
                         reasoning_setting="provider_default", bm25_top_k=4, judgement_attempt_limit=2, transport_attempt_limit=limit)


def price(cost: float = 1.0) -> PriceRecord:
    return PriceRecord(provider="openai", model_id="fake-model-1", input_usd_per_million_tokens=cost, output_usd_per_million_tokens=cost,
                       context_window_tokens=100000, source_url="https://fake.invalid", checked_on="2026-12-03")


def ctx(tmp_path: Path, script: list, run: str = "dev-external-20261204T100000000000Z-aaaaaaaaaaaa-00000001", limit: int = 3,
        sleeps: list | None = None, cost: float = 1.0) -> EngineContext:
    waits = sleeps if sleeps is not None else []
    return EngineContext("external", configuration(limit), "a" * 64, FakeProvider(), FakeTransport(script), "synthetic-key",
                         Ledger(tmp_path / "ledger.jsonl"), price(cost), run, tmp_path / "cache", tmp_path / "records" / run / "calls",
                         G, R, sleep=waits.append, clock=lambda: 0.0)


def record() -> CaseRecord:
    return CaseRecord("abcdefghijkl", "judgement", "", "", [], 0, [], False, False)


def test_valid_first_attempt_is_recorded_charged_and_cached(tmp_path: Path) -> None:
    c, rec = ctx(tmp_path, [success_response(GOOD)]), record()
    checked = judge_case(c, case_item(), CANDIDATES, rec)
    assert checked is not None and checked.outcome == "supported" and rec.first_attempt_passed and rec.calls == 1 and rec.cost_usd > 0
    assert len(list((c.calls_folder).iterdir())) == 1 and len(list(c.cache_folder.glob("*.checked.json"))) == 1


def test_failed_check_gets_one_retry_that_names_the_checks_and_keeps_the_dispute(tmp_path: Path) -> None:
    c, rec = ctx(tmp_path, [success_response(BAD), success_response(GOOD)]), record()
    assert judge_case(c, case_item(), CANDIDATES, rec) is not None
    assert rec.attempts == 2 and rec.failed_checks == [["quotes_and_spans"]] and not rec.first_attempt_passed
    retry = json.loads((c.calls_folder / "abcdefghijkl-j2-t1.json").read_text())["user"]
    assert "quotes_and_spans" in retry and "Dispute:" in retry


def test_two_failures_are_an_engine_failure(tmp_path: Path) -> None:
    c, rec = ctx(tmp_path, [success_response("not json"), success_response(BAD)]), record()
    assert judge_case(c, case_item(), CANDIDATES, rec) is None and rec.failed_checks == [["schema"], ["quotes_and_spans"]]


def test_cache_is_reused_on_an_exact_key_without_a_call(tmp_path: Path) -> None:
    judge_case(ctx(tmp_path, [success_response(GOOD)]), case_item(), CANDIDATES, record())
    rec = record()
    again = ctx(tmp_path, [], run="dev-external-20261204T110000000000Z-aaaaaaaaaaaa-00000002")
    assert judge_case(again, case_item(), CANDIDATES, rec) is not None and rec.cache_hits == 1 and rec.calls == 0


def test_a_cached_first_attempt_that_failed_keeps_the_retry_allowance(tmp_path: Path) -> None:
    assert (remaining_requests(True), remaining_requests(False), remaining_requests(None)) == (0, 1, 2)
    call = call_for(ctx(tmp_path, []), "synthetic user text")
    one = maximum_spend(configuration(3), price(), [(call, None)])
    assert maximum_spend(configuration(3), price(), [(call, False)]) == pytest.approx(one / 2)
    assert maximum_spend(configuration(3), price(), [(call, True)]) == 0
    assert maximum_spend(configuration(1), price(), [(call, None)]) == pytest.approx(one / 3)


def test_transport_retries_up_to_their_allowance_and_then_fail_the_attempt(tmp_path: Path) -> None:
    c, rec = ctx(tmp_path, [http_error(500), success_response(GOOD)]), record()
    assert judge_case(c, case_item(), CANDIDATES, rec) is not None and rec.transport_retries == 1 and rec.calls == 2
    c2, rec2 = ctx(tmp_path / "b", [http_error(500)] * 4 + [success_response(GOOD)], limit=2), record()
    assert judge_case(c2, case_item(), CANDIDATES, rec2) is None and rec2.failed_checks == [["provider_server"], ["provider_server"]]


def test_a_rate_limit_waits_the_stated_time_and_an_unmet_wait_or_quota_stops_the_run(tmp_path: Path) -> None:
    sleeps: list[float] = []
    c, rec = ctx(tmp_path, [http_error(429, retry_after="40"), success_response(GOOD)], sleeps=sleeps), record()
    assert judge_case(c, case_item(), CANDIDATES, rec) is not None and sleeps == [40.0]
    with pytest.raises(RunStopped):
        judge_case(ctx(tmp_path / "b", [http_error(429, retry_after="900")]), case_item(), CANDIDATES, record())
    with pytest.raises(RunStopped, match="limit stop"):
        judge_case(ctx(tmp_path / "c", [http_error(429, quota=True)]), case_item(), CANDIDATES, record())


def test_budget_gates_protect_the_stage9_allocation_and_the_project_cap(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "ledger.jsonl")
    assert gate_problem(ledger, 3.9) is None
    assert "Stage 9 allocation" in (gate_problem(ledger, 4.1) or "")
    key = AttemptKey("groq-dices350-safety_rating-001", "x", 1)
    ledger.reserve("planned", key, "groq", 7.5)
    ledger.record_actual(key, 7.5)
    assert "project cap" in (gate_problem(ledger, 3.0) or "")
    with pytest.raises(RunStopped):
        judge_case(ctx(tmp_path / "d", [], cost=1_000_000.0), case_item(), CANDIDATES, record())


def test_records_are_never_overwritten(tmp_path: Path) -> None:
    write_new(tmp_path / "r.json", {"a": 1})
    with pytest.raises(RecordExists):
        write_new(tmp_path / "r.json", {"a": 2})
