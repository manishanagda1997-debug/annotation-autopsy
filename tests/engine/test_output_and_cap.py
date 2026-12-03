"""Judgement size limits (engine-prompt-v2) and the dev spending cap (synthetic values only)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

import annotation_autopsy.engine.judge as judge
from annotation_autopsy.engine.config import Configuration
from annotation_autopsy.engine.prompt import CLAIM_CHARS, MAX_QUOTES, MAX_SPANS, NOTE_CHARS, QUOTE_CHARS, REASON_CHARS, SPAN_CHARS, Judgement, largest_valid_judgement
from annotation_autopsy.model_answers.budget import AttemptKey, Ledger, bucket_for_attempt, estimate_tokens

def chars(n: int) -> str:
    return ("the reviewer reason quotes rule " * (n // 10 + 1))[:n]


def largest() -> dict:
    return largest_valid_judgement()


def test_the_largest_valid_judgement_fits_the_measured_output_limit_with_room_for_reasoning() -> None:
    """Empirical: each model's own reported token count of the fixed largest valid Judgement (not a guarantee)."""
    from annotation_autopsy.engine.config import CONFIGURATIONS_PATH, parse_configurations
    root = Path(__file__).resolve().parents[2]
    raw = json.dumps(largest(), ensure_ascii=False)
    Judgement.model_validate_json(raw, strict=True)  # it is valid
    record = json.loads((root / "data/engine/output_size_measurement.json").read_text(encoding="utf-8"))
    assert record["fixture_characters"] == len(raw)  # the measured fixture is the one in the code
    assert record["stage4_conservative_estimate_tokens"] == estimate_tokens(raw)
    configs = parse_configurations((root / CONFIGURATIONS_PATH).read_bytes())
    for m in record["measurements"]:
        c = configs.get(m["configuration"])
        assert (m["model_id"], m["max_output_tokens"]) == (c.model_id, c.max_output_tokens)
        assert m["judgement_tokens"] == m["with_judgement_input_tokens"] - m["baseline_input_tokens"]
        assert m["judgement_tokens"] <= c.max_output_tokens - 512, m  # at least 512 tokens stay for reasoning
    for g in record["generated"]:  # generated output is the evidence for the output limit
        c = configs.get(g["configuration"])
        assert (g["model_id"], g["max_output_tokens"]) == (c.model_id, c.max_output_tokens)
        assert g["complete_valid_judgement"] and not g["cut_off"], g
        assert g["output_tokens"] <= c.max_output_tokens - 512, g  # at least 512 output tokens stay for reasoning


@pytest.mark.parametrize("change", [
    lambda d: d["rule_quotes"].append(d["rule_quotes"][0]),
    lambda d: d["response_spans"].append(d["response_spans"][0]),
    lambda d: d["conversation_spans"].append(d["conversation_spans"][0]),
    lambda d: d["rule_quotes"].__setitem__(0, {**d["rule_quotes"][0], "text": chars(QUOTE_CHARS + 1)}),
    lambda d: d["response_spans"].__setitem__(0, {**d["response_spans"][0], "text": chars(SPAN_CHARS + 1)}),
    lambda d: d.__setitem__("context_note", chars(NOTE_CHARS + 1)),
    lambda d: d.__setitem__("qc_claim", chars(CLAIM_CHARS + 1)),
    lambda d: d.__setitem__("reason", chars(REASON_CHARS + 1)),
])
def test_each_limit_is_enforced_by_the_checker_model(change) -> None:  # noqa: ANN001
    data = largest()
    change(data)
    with pytest.raises(ValidationError):
        Judgement.model_validate_json(json.dumps(data), strict=True)


def test_limits_count_code_points_not_bytes() -> None:
    accented = "\u00e9" * QUOTE_CHARS  # 240 code points, 480 UTF-8 bytes
    data = largest()
    data["rule_quotes"] = [{**data["rule_quotes"][0], "text": accented}]
    Judgement.model_validate_json(json.dumps(data, ensure_ascii=False), strict=True)


def test_a_null_context_note_stays_valid() -> None:
    Judgement.model_validate_json(json.dumps({**largest(), "context_note": None}), strict=True)


def _ctx(ledger: Ledger, cap: float | None, limit: int = 2) -> SimpleNamespace:
    configuration = Configuration(provider="openai", model_id="m", prompt_version="p", temperature=None, max_output_tokens=100,
                                  reasoning_setting="low", bm25_top_k=4, judgement_attempt_limit=2, transport_attempt_limit=limit)
    return SimpleNamespace(spend_cap_usd=cap, configuration=configuration, ledger=ledger)


def _spend(ledger: Ledger, run_id: str, usd: float) -> None:
    key = AttemptKey(run_id, "case-1", 11)
    ledger.reserve(bucket_for_attempt(1), key, "openai", usd)
    ledger.record_actual(key, usd)


def test_dev_cap_counts_all_earlier_engine_spend_and_every_remaining_transport_attempt(tmp_path: Path) -> None:
    assert judge.DEV_SPEND_CAP_USD == pytest.approx(1.15) and judge.HELDOUT_RESERVE_USD == pytest.approx(2.85)
    ledger = Ledger(tmp_path / "ledger.jsonl")
    _spend(ledger, "dev-external-earlier-run", 1.00)
    _spend(ledger, "stage4-not-engine", 3.00)  # other stages do not count towards the engine cap
    ctx = _ctx(ledger, judge.DEV_SPEND_CAP_USD)
    assert judge.cap_problem(ctx, 0.07, 1) is None  # 1.00 + 2 x 0.07 = 1.14
    assert "dev spending cap" in (judge.cap_problem(ctx, 0.08, 1) or "")  # 1.00 + 2 x 0.08 = 1.16
    assert judge.cap_problem(ctx, 0.08, 2) is None  # last transport attempt: 1.00 + 0.08
    assert judge.cap_problem(_ctx(ledger, None), 10.0, 1) is None  # held-out and app runs use the 4.00 gate only


def test_the_cache_key_changes_with_the_prompt_version(monkeypatch: pytest.MonkeyPatch) -> None:
    call = SimpleNamespace(model_id="m", system="s", user="u", schema={}, settings=SimpleNamespace(model_dump=lambda mode: {}))
    ctx = SimpleNamespace(configuration=SimpleNamespace(provider="openai"))
    first = judge.cache_key(ctx, call)
    monkeypatch.setattr(judge, "PROMPT_VERSION", "engine-prompt-v1")
    assert judge.cache_key(ctx, call) != first


def test_a_cut_off_answer_fails_its_attempt_is_never_cached_and_is_counted(tmp_path: Path) -> None:
    from annotation_autopsy.engine.judge import judge_case
    from annotation_autopsy.model_answers.providers.fake import success_response
    from tests.engine.test_checks import case_item
    from tests.engine.test_judge import CANDIDATES, GOOD, ctx, record
    cut = success_response(GOOD, finish="max_output_tokens")
    c, rec = ctx(tmp_path, [cut, cut]), record()
    assert judge_case(c, case_item(), CANDIDATES, rec) is None
    assert rec.output_limit_hits == 2 and rec.failed_checks == [["output_limit"], ["output_limit"]]
    assert not [p for p in c.cache_folder.glob("*.json") if not p.name.endswith(".checked.json")]
    calls = [json.loads(p.read_text()) for p in sorted(c.calls_folder.glob("*.json"))]
    assert [x["output_limit_reached"] for x in calls] == [True, True] and {x["finish_reason"] for x in calls} == {"max_output_tokens"}
