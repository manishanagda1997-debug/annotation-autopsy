"""The model-run script: estimate by default, every check before a live run, resume after a stop (Requirements 6 and 7)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.model_answers.budget import AttemptKey, Ledger
from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, success_response
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry
from annotation_autopsy.rubric_eval.guideline import AGREED_RULES, build_plan, write_plan
from annotation_autopsy.rubric_eval.protocol import ModelProtocol, protocol_problems, schema_sha256, system_sha256, wrapper_sha256
from tests.rubric_eval.test_items import items_file_data
from tests.rubric_eval.test_protocol_and_runner import entry, good_answer

GUIDELINE = "\n".join(sentence for _, sentence in AGREED_RULES) + "\n"
ENV = {"OPENAI_API_KEY": "synthetic", "ANTHROPIC_API_KEY": "synthetic", "GOOGLE_API_KEY": "synthetic", "GROQ_API_KEY": "synthetic"}


def models() -> list[dict[str, Any]]:
    free = {"input_usd_per_million_tokens": 0.0, "output_usd_per_million_tokens": 0.0, "paid": False}
    cheap = {"input_usd_per_million_tokens": 1.0, "output_usd_per_million_tokens": 5.0}
    return [entry(name="m-openai", **cheap).model_dump(mode="json"), entry(name="m-anthropic", provider="anthropic", **cheap).model_dump(mode="json"),
            entry(name="m-google", provider="google", **free).model_dump(mode="json"),
            entry(name="m-groq", provider="groq", **free).model_dump(mode="json")]


def make_repo(tmp_path: Path, model_list: list[dict[str, Any]] | None = None) -> Path:
    repo = tmp_path / "repo"
    data = repo / "data" / "rubric_eval"
    data.mkdir(parents=True)
    (data / "rubric_guideline_v1.md").write_text(GUIDELINE, encoding="utf-8", newline="\n")
    plan = build_plan(GUIDELINE)
    write_plan(data / "plan_v1.json", plan)
    (data / "items_v1.json").write_text(json.dumps(items_file_data()))
    protocol = {"schema_version": 1, "kind": "rubric_model_protocol", "guideline_sha256": plan.guideline_sha256,
                "items_sha256": hashlib.sha256((data / "items_v1.json").read_bytes()).hexdigest(), "system_sha256": system_sha256(),
                "wrapper_sha256": wrapper_sha256(), "schema_sha256": schema_sha256(), "run_date": "2026-12-03", "ceiling_usd": 3.0,
                "stage9_reserve_usd": 4.0, "models": models() if model_list is None else model_list}
    (data / "model_protocol_v1.json").write_text(json.dumps(protocol))
    (repo / "data" / "model_answers").mkdir(parents=True)
    (repo / "data" / "model_answers" / "providers.json").write_text(json.dumps(
        {"providers": [{"provider": p, "key_env": f"{p.upper()}_API_KEY"} for p in ("openai", "anthropic", "google", "groq")]}))
    return repo


def fake_registry() -> ProviderRegistry:
    return ProviderRegistry({name: FakeProvider() for name in ("openai", "anthropic", "google", "groq")})


def call(repo: Path, args: list[str], **kwargs: Any) -> tuple[int, list[str]]:
    import rubric_run_models as script

    lines: list[str] = []
    defaults: dict[str, Any] = {"out": lines.append, "ask": lambda _prompt: "m-openai", "environ": ENV, "registry": fake_registry(),
                                "committed": lambda _path: True}
    defaults.update(kwargs)
    try:
        return script.run([*args, "--root", str(repo)], **defaults), lines
    except script.Stop as stop:
        return stop.code, [*lines, str(stop)]


def test_estimate_sends_nothing_and_shows_prices_estimate_and_maximum(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    code, lines = call(repo, [], transport=FakeTransport([]))
    assert code == 0 and lines[-1] == "gates: PASS"
    assert any("m-openai" in line and "maximum" in line and "per million" in line for line in lines)
    assert any("unpaid tier" in line and "m-google" in line for line in lines)
    assert not (repo / "data" / "processed").exists()


def test_protocol_problems_name_every_changed_input_and_the_model_set(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    protocol = ModelProtocol.model_validate_json((repo / "data" / "rubric_eval" / "model_protocol_v1.json").read_bytes())
    assert protocol_problems(protocol, protocol.guideline_sha256, protocol.items_sha256) == []
    problems = protocol_problems(protocol, "x" * 64, "y" * 64)
    assert any("Guideline" in p for p in problems) and any("Items_File" in p for p in problems)
    bad = models()
    bad[2]["input_usd_per_million_tokens"] = 1.0
    bad[3]["provider"] = "openai"
    protocol = protocol.model_copy(update={"models": ModelProtocol.model_validate({**protocol.model_dump(), "models": bad}).models})
    problems = protocol_problems(protocol, protocol.guideline_sha256, protocol.items_sha256)
    assert any("unpaid model carries no price" in p for p in problems) and any("exactly one model each" in p for p in problems)


def test_a_changed_items_file_refuses_both_modes(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / "data" / "rubric_eval" / "items_v1.json").write_text(json.dumps(items_file_data()) + " ")
    assert call(repo, [])[0] == 3 and call(repo, ["--live", "--model", "m-openai"])[0] == 3


def test_live_run_needs_commit_key_and_typed_confirmation(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    assert call(repo, ["--live", "--model", "m-openai"], committed=lambda _p: False, transport=FakeTransport([]))[0] == 3
    assert call(repo, ["--live", "--model", "m-openai"], environ={}, transport=FakeTransport([]))[0] == 3
    code, lines = call(repo, ["--live", "--model", "m-openai"], ask=lambda _p: "no", transport=FakeTransport([]))
    assert code == 3 and "nothing was sent" in lines[-1]
    assert call(repo, ["--live"])[0] == 2 and call(repo, ["--live", "--model", "nobody"], transport=FakeTransport([]))[0] == 2


def test_live_run_writes_raw_records_and_a_summary_without_model_text_and_never_repeats(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    count = len(items_file_data()["items"])
    code, lines = call(repo, ["--live", "--model", "m-openai"], transport=FakeTransport([success_response(good_answer()) for _ in range(count)]))
    assert code == 0, lines
    summary_path = repo / "data" / "rubric_eval" / "runs" / "rubric-m-openai-r1.json"
    summary = json.loads(summary_path.read_text())
    assert summary["valid_items"] == count and "Synthetic reason" not in summary_path.read_text()
    assert len(list((repo / "data" / "processed" / "model_runs" / "rubric-m-openai-r1" / "attempts").iterdir())) == count
    assert call(repo, ["--live", "--model", "m-openai"], transport=FakeTransport([]))[0] == 3


def test_a_stopped_run_continues_without_resending_stored_attempts(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    count = len(items_file_data()["items"])
    with pytest.raises(AssertionError, match="no scripted response"):  # the run stops part-way, as after a closed terminal
        call(repo, ["--live", "--model", "m-openai"], transport=FakeTransport([success_response(good_answer()) for _ in range(2)]))
    code, lines = call(repo, ["--live", "--model", "m-openai"],
                       transport=FakeTransport([success_response(good_answer()) for _ in range(count - 2)]))
    assert code == 0, lines
    summary = json.loads((repo / "data" / "rubric_eval" / "runs" / "rubric-m-openai-r1.json").read_text())
    # The call in flight at the stop counts as a failed first attempt, still charged at its reservation; its retry answers.
    assert summary["valid_items"] == count and summary["attempts"] == count + 1 and summary["provider_errors"] == {"interrupted": 1}


def test_gates_refuse_a_run_whose_maximum_would_eat_the_stage9_reserve(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    ledger = Ledger(repo / "data" / "model_answers" / "ledger.jsonl")
    key = AttemptKey("groq-dices350-safety_rating-001", "x", 1)
    ledger.reserve("planned", key, "groq", 5.99)
    ledger.record_actual(key, 5.99)
    code, lines = call(repo, [])
    assert code == 3 and "Stage 9" in lines[-1]
    assert call(repo, ["--live", "--model", "m-openai"], transport=FakeTransport([]))[0] == 3


@pytest.mark.parametrize("word", ["sk-", "Bearer"])
def test_script_never_prints_the_key(tmp_path: Path, word: str) -> None:
    repo = make_repo(tmp_path)
    secret = f"{word}synthetic-secret-value"
    count = len(items_file_data()["items"])
    _, lines = call(repo, ["--live", "--model", "m-openai"], environ={**ENV, "OPENAI_API_KEY": secret},
                    transport=FakeTransport([success_response(good_answer()) for _ in range(count)]))
    assert all(secret not in line for line in lines)
