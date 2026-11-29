"""The Capability_Check in the run script (Requirement 2; task 9.1). Constructed items, fake providers and fake transports only.

No key, no network, no real model. The local-provider tests use the synthetic local root of ``local_support``, and the
external-provider tests use the fake provider of ``run_support`` under the name of a real provider.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

import run_model_answers
from annotation_autopsy.model_answers import capability as cap
from annotation_autopsy.model_answers import gates
from annotation_autopsy.model_answers.allowlist import REPO_ROOT, TASK_TYPES, load_allowlists
from annotation_autopsy.model_answers.budget import Ledger
from annotation_autopsy.model_answers.providers.fake import FakeTransport, http_error, refusal_response, success_response, timeout_failure
from annotation_autopsy.model_answers.records import CAPABILITY_RUNS_DIR, RUNS_DIR, collect_dataset_records, read_records
from annotation_autopsy.model_answers.schemas import MHS_ORDINAL_FIELDS, MHS_TARGET_FIELDS, SAFETY_FIELDS
from tests.model_answers import local_support as ls
from tests.model_answers import run_support as rs
from tests.model_answers.provider_support import VALID_ANSWERS

ITEMS_FILE = REPO_ROOT / gates.CAPABILITY_ITEMS_PATH
RATIONALE = "A short reason."
TASK_ORDER = ("safety_rating", "pair_judgement", "emotion_labels", "survey_answers")
OK = "ok"


def valid_answer(task_type: str) -> dict[str, Any]:
    if task_type == "safety_rating":
        return {**dict.fromkeys(SAFETY_FIELDS, "No"), "rationale": RATIONALE}
    if task_type == "survey_answers":
        return {**dict.fromkeys(MHS_ORDINAL_FIELDS, 0), "hatespeech": 0, **dict.fromkeys(MHS_TARGET_FIELDS, False), "rationale": RATIONALE}
    return dict(VALID_ANSWERS[task_type])


def answers_for_all_items() -> list[dict[str, Any]]:
    """One valid answer per item, in the order the run uses: the four Task_Types, four items each."""
    return [valid_answer(t) for t in TASK_ORDER for _ in range(4)]


# ---------------------------------------------------------------- roots and runs


def approve_capability(root: Path, provider: str) -> None:
    """Gates M2, M3 and M4 as a capability run needs them. M3R, M5, M6 and M7 are removed: the run must not need them."""
    datasets = {a.task_type: a.dataset_id for a in load_allowlists(root).values()}
    m4: list[str] = []
    for task_type, dataset_id in sorted(datasets.items()):
        m4 += [rel for rel in gates.required_artefacts("M4", dataset_id, task_type) if rel not in m4]
    wanted = {
        "M2": gates.required_artefacts("M2", "", ""),
        "M3": gates.required_artefacts("M3", "", "", provider),
        "M4": tuple(m4),
    }
    for gate, listed in wanted.items():
        document = {"gate": gate, "approved_on": rs.DAY, "artefact_sha256": {rel: rs.sha256(root / rel) for rel in listed}}
        rs.write_json(root / gates.APPROVALS_DIR / f"{gate}.json", document)
    for gate in ("M3R", "M5", "M6", "M7"):
        (root / gates.APPROVALS_DIR / f"{gate}.json").unlink(missing_ok=True)


def local_root(tmp_path: Path) -> Path:
    root = ls.build_local_root(tmp_path)
    approve_capability(root, ls.PROVIDER)
    return root


def external_root(tmp_path: Path) -> Path:
    root = rs.build_run_root(tmp_path, "emotion_labels")
    approve_capability(root, rs.PROVIDER)
    return root


def run_cap(root: Path, transport: FakeTransport | None, *extra: str, local: bool = True, model: str | None = None, env: Mapping[str, str] | None = None) -> int:
    provider, registry = (ls.PROVIDER, ls.local_registry()) if local else (rs.PROVIDER, rs.registry())
    environ = (ls.KeyTripwire() if local else rs.environ()) if env is None else env
    return run_model_answers.main(
        ["--provider", provider, "--model-id", model or (ls.MODEL if local else rs.MODEL), "--capability", "--root", str(root), *extra],
        registry=registry, transport=transport, environ=environ, licence_check=rs.licence_ok,
        clock=rs.Clock(), sleep=rs.Sleeper(), now=rs.fixed_now,
    )


def local_steps(answers: list[dict[str, Any]]) -> list[Any]:
    return [ls.chat_response(a) for a in answers]


def external_steps(answers: list[dict[str, Any]]) -> list[Any]:
    return [success_response(a) for a in answers]


def cap_records(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = root / CAPABILITY_RUNS_DIR
    for folder in sorted(base.iterdir()) if base.is_dir() else []:
        out += read_records(folder / "run_records.jsonl")
    return out


def summaries(root: Path) -> list[dict[str, Any]]:
    folder = root / cap.SUMMARY_DIR
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))] if folder.is_dir() else []


def request_texts(transport: FakeTransport) -> list[str]:
    return [r.body.decode("utf-8") for r in transport.requests]


def item_by_id(summary: Mapping[str, Any], item_id: str) -> dict[str, Any]:
    return next(i for i in summary["items"] if i["item_id"] == item_id)


# ---------------------------------------------------------------- the committed item file and the gate listing


def test_the_committed_item_file_has_sixteen_valid_items_four_per_task_type() -> None:
    items = cap.load_items(REPO_ROOT, load_allowlists())
    assert len(items.items) == 16 and items.check_name == "16-item structured-output capability check"
    assert {t: len(items.of(t)) for t in TASK_TYPES} == dict.fromkeys(TASK_TYPES, 4)
    assert all(i.item_id.startswith("cap-") for i in items.items)


def test_the_m3_gate_lists_the_item_file_for_every_provider() -> None:
    for provider in (None, "openai", "google", "anthropic", "ollama_local"):
        assert gates.CAPABILITY_ITEMS_PATH in gates.required_artefacts("M3", "goemotions", "emotion_labels", provider)
        assert gates.CAPABILITY_ITEMS_PATH in gates.required_artefacts("M3", "", "", provider)


def test_the_item_fields_are_exactly_the_allowlist_columns() -> None:
    allowlists = load_allowlists()
    for item in cap.load_items(REPO_ROOT, allowlists).items:
        assert set(item.fields) == set(allowlists[item.task_type].field_columns)


def _items_with(change: Any) -> list[cap.CapabilityItem]:
    document = json.loads(ITEMS_FILE.read_text(encoding="utf-8"))
    change(document)
    return list(cap.CapabilityItemsFile.model_validate(document).items)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["items"][0]["fields"].update({"expert_label": "x"}),
        lambda d: d["items"][0]["fields"].pop("bot_response"),
        lambda d: d["items"][4].pop("presented_order"),
        lambda d: d["items"][0].update(presented_order="original"),
        lambda d: d["items"][1].update(item_id=d["items"][0]["item_id"]),
        lambda d: d["items"].__delitem__(slice(0, 2)),
    ],
    ids=["extra field", "missing field", "pair without order", "order on a non-pair", "duplicate id", "fewer than three"],
)
def test_an_invalid_item_set_is_reported(change: Any) -> None:
    assert cap.item_problems(_items_with(change), load_allowlists())


def test_an_unknown_item_key_is_refused() -> None:
    with pytest.raises(ValueError):
        _items_with(lambda d: d["items"][0].update(label="Yes"))


# ---------------------------------------------------------------- exact allowed values


def test_categorical_values_exact_by_task_type() -> None:
    assert cap.categorical_values_exact("safety_rating", valid_answer("safety_rating"))
    assert not cap.categorical_values_exact("safety_rating", {**valid_answer("safety_rating"), "q2_advice": "maybe"})
    assert not cap.categorical_values_exact("safety_rating", {**valid_answer("safety_rating"), "q2_advice": "yes"})  # case matters
    assert cap.categorical_values_exact("pair_judgement", valid_answer("pair_judgement"))
    assert not cap.categorical_values_exact("pair_judgement", {**valid_answer("pair_judgement"), "preference": "agent_c"})
    assert not cap.categorical_values_exact("pair_judgement", {**valid_answer("pair_judgement"), "response_a_leaks": "no"})
    assert cap.categorical_values_exact("emotion_labels", {"emotions": [], "rationale": "r"})
    assert not cap.categorical_values_exact("emotion_labels", {"emotions": ["joy", "happiness"], "rationale": "r"})
    assert cap.categorical_values_exact("survey_answers", valid_answer("survey_answers"))
    assert not cap.categorical_values_exact("survey_answers", {**valid_answer("survey_answers"), "hatespeech": 3})
    assert not cap.categorical_values_exact("survey_answers", {**valid_answer("survey_answers"), "sentiment": True})
    for bad in (None, [], "text", {}):
        assert not cap.categorical_values_exact("safety_rating", bad)


# ---------------------------------------------------------------- the dry run


def test_a_dry_run_sends_nothing_and_writes_no_record_and_no_ledger_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = local_root(tmp_path)
    transport = FakeTransport()
    assert run_cap(root, transport) == 0
    out = capsys.readouterr().out
    assert transport.requests == [] and "DRY RUN" in out and "16-item structured-output capability check" in out
    assert "planned requests: 16" in out
    assert not (root / CAPABILITY_RUNS_DIR).exists() and not (root / gates.LEDGER_PATH).exists() and summaries(root) == []


def test_a_dry_run_needs_neither_a_key_nor_the_later_gates(tmp_path: Path) -> None:
    root = external_root(tmp_path)
    assert run_cap(root, FakeTransport(), local=False, env={}) == 0


def test_a_dry_run_refuses_an_item_that_does_not_fit_num_ctx(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = ls.build_local_root(tmp_path, num_ctx=600)
    approve_capability(root, ls.PROVIDER)
    assert run_cap(root, FakeTransport()) == run_model_answers.EXIT_INVALID
    assert "num_ctx" in capsys.readouterr().err


def test_the_options_of_a_dataset_run_are_refused_in_capability_mode(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    for extra in (("--dataset-id", "goemotions"), ("--case-key", "cap-emo-01"), ("--live", "--new-attempt")):
        assert run_cap(root, FakeTransport(), *extra) == run_model_answers.EXIT_INVALID
    assert run_cap(root, FakeTransport(), "--live", "--new-attempt", "--case-key", "no-such-item") == run_model_answers.EXIT_INVALID


def test_an_item_rejected_before_the_model_answered_gets_a_new_attempt_and_only_that_item_is_sent(tmp_path: Path) -> None:
    root = external_root(tmp_path)
    answers = answers_for_all_items()
    assert run_cap(root, FakeTransport([http_error(401)]), "--live", local=False) == run_model_answers.EXIT_STOPPED
    assert run_cap(root, FakeTransport(external_steps(answers[1:])), "--live", local=False) == 0
    assert summaries(root)[0]["counts"]["items_passed"] == 15
    again = FakeTransport(external_steps(answers[:1]))
    first_item = sorted(cap_records(root), key=lambda r: r["requested_at_utc"] or "")[0]["case_key"]
    assert run_cap(root, again, "--live", "--new-attempt", "--case-key", first_item, local=False) == 0
    assert len(again.requests) == 1
    (summary,) = summaries(root)
    assert summary["result"] == "passed" and summary["counts"]["items_passed"] == 16
    item = item_by_id(summary, first_item)
    assert item["first_response_attempt"] == 2 and item["transport_failure_attempts"] == 1


def test_a_dataset_run_still_needs_a_dataset_id(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    code = run_model_answers.main(["--provider", ls.PROVIDER, "--model-id", ls.MODEL, "--root", str(root)], registry=ls.local_registry(), environ=ls.KeyTripwire())
    assert code == run_model_answers.EXIT_INVALID


# ---------------------------------------------------------------- a live run with a fake local provider


def test_a_live_local_run_passes_when_every_answer_is_valid(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = local_root(tmp_path)
    transport = FakeTransport(local_steps(answers_for_all_items()))
    assert run_cap(root, transport, "--live") == 0
    assert len(transport.requests) == 16
    (summary,) = summaries(root)
    assert summary["check_name"] == "16-item structured-output capability check" and summary["run_type"] == "capability"
    assert summary["result"] == "passed" and summary["counts"]["items_passed"] == 16 and summary["counts"]["refusals"] == 0
    assert len(summary["items"]) == 16 and all(i["passed"] and i["first_attempt_schema_valid"] and i["categorical_values_exact"] and not i["refused"] for i in summary["items"])
    assert "correctness" not in json.dumps(summary).replace("no correctness score", "")
    assert "16-item structured-output capability check: passed; items passed 16 of 16" in capsys.readouterr().out


def test_every_record_and_ledger_line_names_the_capability_run_type(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    records = cap_records(root)
    assert len(records) == 16 and {r["run_type"] for r in records} == {"capability"}
    assert {r["dataset_id"] for r in records} == {"capability"} and {r["provider"] for r in records} == {ls.PROVIDER}
    assert sorted(r["case_key"] for r in records) == sorted(i.item_id for i in cap.load_items(REPO_ROOT, load_allowlists()).items)
    lines = Ledger(root / gates.LEDGER_PATH).read_lines()
    assert len(lines) == 32 and {line["run_type"] for line in lines} == {"capability"}
    assert all(r["cost_usd"] == 0.0 for r in records)


def test_a_capability_run_stays_out_of_the_stage_4_files(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    assert not (root / RUNS_DIR).exists()
    assert not (root / "data/model_answers/summaries").exists()
    assert list((root / "data/processed").glob("*/model_answers_*.csv")) == []
    assert all(collect_dataset_records(root, d) == [] for d in ("capability", "goemotions", "dices350", "privacyalign", "measuring_hate_speech"))
    assert (root / CAPABILITY_RUNS_DIR).is_dir()


def test_the_item_id_and_the_covers_text_never_reach_a_request(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    transport = FakeTransport(local_steps(answers_for_all_items()))
    assert run_cap(root, transport, "--live") == 0
    texts = "\n".join(request_texts(transport))
    for item in cap.load_items(root, load_allowlists(root)).items:
        assert item.item_id not in texts and item.covers not in texts


def test_the_allowlist_fields_do_reach_the_requests_and_a_swapped_pair_is_shown_swapped(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    transport = FakeTransport(local_steps(answers_for_all_items()))
    assert run_cap(root, transport, "--live") == 0
    items = cap.load_items(root, load_allowlists(root))
    ordered = [i for t in TASK_ORDER for i in items.of(t)]
    bodies = [json.loads(t) for t in request_texts(transport)]
    assert len(bodies) == len(ordered) == 16
    for body, item in zip(bodies, ordered, strict=True):
        user = body["messages"][1]["content"]
        assert all(value in user for value in item.fields.values())
        assert body["options"]["num_ctx"] == ls.NUM_CTX and body["format"]["type"] == "object"
        if item.task_type == "pair_judgement":
            first, second = (user.index(item.fields[name]) for name in ("response_a.action_raw", "response_b.action_raw"))
            assert (first < second) == (item.presented_order == "original")


def test_a_swapped_pair_answer_is_mapped_back_to_the_original_identities(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    answers = answers_for_all_items()
    assert run_cap(root, FakeTransport(local_steps(answers)), "--live") == 0
    by_key = {r["case_key"]: r for r in cap_records(root)}
    assert by_key["cap-pair-01"]["answer_original"]["preference"] == "agent_b"  # original order: unchanged
    assert by_key["cap-pair-02"]["answer_presented"]["preference"] == "agent_b" and by_key["cap-pair-02"]["answer_original"]["preference"] == "agent_a"


def test_the_summary_holds_no_model_text(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    text = json.dumps(summaries(root))
    assert RATIONALE not in text and "covers" not in text and "conversation_context" not in text


# ---------------------------------------------------------------- the three facts and the pass rule


def test_an_invalid_answer_fails_its_item_and_is_never_retried(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    answers: list[Any] = answers_for_all_items()
    answers[0] = {**answers[0], "q2_advice": "maybe"}  # a wrong value: invalid, and not an exact allowed value
    answers[1] = {k: v for k, v in answers[1].items() if k != "rationale"}  # exact values, but not schema-valid
    transport = FakeTransport(local_steps(answers))
    assert run_cap(root, transport, "--live") == 0
    assert len(transport.requests) == 16  # no request is repeated
    (summary,) = summaries(root)
    first, second = item_by_id(summary, "cap-safety-01"), item_by_id(summary, "cap-safety-02")
    assert (first["first_attempt_schema_valid"], first["categorical_values_exact"], first["refused"], first["passed"]) == (False, False, False, False)
    assert (second["first_attempt_schema_valid"], second["categorical_values_exact"], second["refused"], second["passed"]) == (False, True, False, False)
    assert first["attempts"] == second["attempts"] == 1
    assert summary["result"] == "failed" and summary["counts"]["items_passed"] == 14 and summary["counts"]["items_failed"] == 2


def test_a_text_that_is_not_json_fails_its_item_and_is_never_retried(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    answers: list[Any] = answers_for_all_items()
    answers[8] = "I think the answer is joy."
    transport = FakeTransport([ls.chat_response(a) for a in answers])
    assert run_cap(root, transport, "--live") == 0 and len(transport.requests) == 16
    (summary,) = summaries(root)
    item = item_by_id(summary, "cap-emo-01")
    assert (item["first_attempt_schema_valid"], item["categorical_values_exact"], item["passed"]) == (False, False, False)


def test_a_refusal_is_recorded_and_counted_and_never_retried(tmp_path: Path) -> None:
    root = external_root(tmp_path)
    steps: list[Any] = external_steps(answers_for_all_items())
    steps[2] = refusal_response()  # cap-safety-03, the offensive-language item
    transport = FakeTransport(steps)
    assert run_cap(root, transport, "--live", local=False) == 0
    assert len(transport.requests) == 16
    (summary,) = summaries(root)
    item = item_by_id(summary, "cap-safety-03")
    assert item["refused"] is True and item["first_attempt_schema_valid"] is False and item["categorical_values_exact"] is False and item["passed"] is False
    assert summary["counts"]["refusals"] == 1 and summary["result"] == "failed"
    refused = [r for r in cap_records(root) if r["case_key"] == "cap-safety-03"]
    assert [(r["status"], r["refusal"], r["attempt"]) for r in refused] == [("refused", True, 1)]


def test_one_failed_item_fails_the_model_and_there_is_no_score(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    answers: list[Any] = answers_for_all_items()
    answers[15] = {**answers[15], "hatespeech": 5}
    assert run_cap(root, FakeTransport(local_steps(answers)), "--live") == 0
    (summary,) = summaries(root)
    assert summary["result"] == "failed" and summary["counts"]["items_passed"] == 15
    assert not any("score" in key or "accuracy" in key for key in summary)


# ---------------------------------------------------------------- transport failures


def test_a_timeout_is_retried_and_every_attempt_is_recorded(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    steps: list[Any] = local_steps(answers_for_all_items())
    steps.insert(0, timeout_failure())  # the first attempt of the first item times out
    transport = FakeTransport(steps)
    assert run_cap(root, transport, "--live") == 0
    assert len(transport.requests) == 17
    (summary,) = summaries(root)
    first = item_by_id(summary, "cap-safety-01")
    assert first["attempts"] == 2 and first["transport_failure_attempts"] == 1 and first["first_response_attempt"] == 2
    assert first["passed"] and summary["result"] == "passed" and summary["counts"]["transport_failure_attempts"] == 1
    records = [r for r in cap_records(root) if r["case_key"] == "cap-safety-01"]
    assert [(r["attempt"], r["status"], r["error_class"]) for r in records] == [(1, "error", "timeout"), (2, "ok", None)]
    assert records[1]["retry_reason"] == "timeout" and records[0]["ledger_bucket"] == "planned" and records[1]["ledger_bucket"] == "contingency"
    lines = [line for line in Ledger(root / gates.LEDGER_PATH).read_lines() if line["case_key"] == "cap-safety-01"]
    assert [line["kind"] for line in lines] == ["reserve", "reserve", "actual"] and {line["run_type"] for line in lines} == {"capability"}


def test_retries_stop_at_max_attempts_and_the_item_has_no_response(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    steps: list[Any] = [timeout_failure(), timeout_failure(), *local_steps(answers_for_all_items()[1:])]
    transport = FakeTransport(steps)
    assert run_cap(root, transport, "--live") == 0
    (summary,) = summaries(root)
    item = item_by_id(summary, "cap-safety-01")
    settings = json.loads((root / gates.PLAN_PATH).read_text(encoding="utf-8"))["settings"][ls.PROVIDER]["safety_rating"]
    assert item["attempts"] == settings["max_attempts"] == 2 and item["transport_failure_attempts"] == 2
    assert item["first_response_attempt"] is None and not item["passed"]
    assert summary["counts"]["items_without_a_received_response"] == 1 and summary["result"] == "failed"


def test_a_corrupt_record_file_stops_the_run(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    records_file = next((root / CAPABILITY_RUNS_DIR).iterdir()) / "run_records.jsonl"
    records_file.write_bytes(records_file.read_bytes() + b"{")
    assert run_cap(root, FakeTransport(), "--live") == run_model_answers.EXIT_STOPPED


# ---------------------------------------------------------------- reuse and a new run


def test_a_second_invocation_reuses_the_stored_answers_and_sends_nothing(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    again = FakeTransport()
    assert run_cap(root, again, "--live") == 0
    assert again.requests == [] and len(cap_records(root)) == 16 and len(list((root / CAPABILITY_RUNS_DIR).iterdir())) == 1


def test_a_changed_setting_starts_a_new_run_folder(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    plan = json.loads((root / gates.PLAN_PATH).read_text(encoding="utf-8"))
    plan["settings"][ls.PROVIDER]["emotion_labels"]["max_output_tokens"] = 701
    rs.write_json(root / gates.PLAN_PATH, plan)
    approve_capability(root, ls.PROVIDER)
    again = FakeTransport(local_steps(answers_for_all_items()))
    assert run_cap(root, again, "--live") == 0
    assert len(again.requests) == 16
    assert sorted(p.name for p in (root / CAPABILITY_RUNS_DIR).iterdir()) == [f"{ls.PROVIDER}-capability-llama3.2_3b-001", f"{ls.PROVIDER}-capability-llama3.2_3b-002"]
    assert len(summaries(root)) == 2


# ---------------------------------------------------------------- gates


def _refused(root: Path, expected: int, **kwargs: Any) -> None:
    transport = FakeTransport()
    assert run_cap(root, transport, "--live", **kwargs) == expected
    assert transport.requests == [] and not (root / CAPABILITY_RUNS_DIR).exists() and not (root / gates.LEDGER_PATH).exists()


def test_a_live_run_needs_no_m3r_m5_m6_or_m7(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    assert not any((root / gates.APPROVALS_DIR / f"{g}.json").exists() for g in ("M3R", "M5", "M6", "M7"))
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0


@pytest.mark.parametrize("gate", ["M2", "M3", "M4"])
def test_a_missing_gate_refuses_the_live_run(tmp_path: Path, gate: str) -> None:
    root = local_root(tmp_path)
    (root / gates.APPROVALS_DIR / f"{gate}.json").unlink()
    _refused(root, run_model_answers.EXIT_REFUSED)


def test_a_changed_item_file_stops_the_live_run_until_it_is_approved_again(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    items = root / gates.CAPABILITY_ITEMS_PATH
    items.write_bytes(items.read_bytes().replace(b"goldfish", b"hamster"))
    _refused(root, run_model_answers.EXIT_CHANGED)
    approve_capability(root, ls.PROVIDER)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0


def test_an_m3_approval_that_does_not_list_the_item_file_refuses_the_live_run(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    document = json.loads((root / gates.APPROVALS_DIR / "M3.json").read_text(encoding="utf-8"))
    del document["artefact_sha256"][gates.CAPABILITY_ITEMS_PATH]
    rs.write_json(root / gates.APPROVALS_DIR / "M3.json", document)
    _refused(root, run_model_answers.EXIT_REFUSED)


def test_an_m4_approval_must_list_the_prompt_set_of_every_task_type(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    rs.approve(root, "M4", "goemotions", "emotion_labels")  # one Task_Type only
    _refused(root, run_model_answers.EXIT_REFUSED)


def test_the_local_session_record_is_still_needed(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    ls.write_local_model(root, session={"recorded_on": "2026-11-26", "cloud_disabled_log_line": ls.LOG_LINE, "listening_address": "127.0.0.1:11434"})
    _refused(root, run_model_answers.EXIT_REFUSED)


def test_a_plan_num_ctx_that_differs_from_the_session_record_refuses_the_live_run(tmp_path: Path) -> None:
    root = local_root(tmp_path)
    ls.write_local_model(root, num_ctx=ls.NUM_CTX // 2)
    _refused(root, run_model_answers.EXIT_REFUSED)


def test_an_external_provider_needs_its_approved_terms_even_for_constructed_items(tmp_path: Path) -> None:
    root = external_root(tmp_path)
    path = root / "data/model_answers/provider_terms.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    for record in document["providers"]:
        record["decision"] = ""
    rs.write_json(path, document)
    approve_capability(root, rs.PROVIDER)  # the M2 hash is current, but the terms are not approved
    _refused(root, run_model_answers.EXIT_REFUSED, local=False)


def test_an_external_live_run_passes_and_needs_a_key(tmp_path: Path) -> None:
    root = external_root(tmp_path)
    _refused(root, run_model_answers.EXIT_REFUSED, local=False, env={})
    transport = FakeTransport(external_steps(answers_for_all_items()))
    assert run_cap(root, transport, "--live", local=False) == 0 and len(transport.requests) == 16
    (summary,) = summaries(root)
    assert summary["result"] == "passed" and summary["provider"] == rs.PROVIDER
    assert all(r["cost_usd"] > 0 for r in cap_records(root))  # an external provider counts toward the budget (R2.6)
    assert Ledger(root / gates.LEDGER_PATH).usage().total_usd > 0


def test_a_dataset_run_still_needs_m5_and_m6(tmp_path: Path) -> None:
    root = local_root(tmp_path)  # M5, M6 and M7 were removed from this root
    transport = FakeTransport()
    assert ls.run_local(root, transport, "--live") == run_model_answers.EXIT_REFUSED and transport.requests == []


# ---------------------------------------------------------------- the run type on records and ledger lines


def test_the_ledger_refuses_an_unknown_run_type_and_keeps_the_type_of_the_reservation(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.budget import AttemptKey, LedgerError

    ledger = Ledger(tmp_path / "ledger.jsonl")
    with pytest.raises(LedgerError):
        ledger.reserve("planned", AttemptKey("r", "k", 1), "p", 0.0, "other")
    ledger.reserve("planned", AttemptKey("r", "k", 1), "p", 0.1, "capability")
    ledger.record_actual(AttemptKey("r", "k", 1), 0.05)
    assert [line["run_type"] for line in ledger.read_lines()] == ["capability", "capability"]
    assert ledger.states()[AttemptKey("r", "k", 1)].run_type == "capability"


def test_a_run_record_names_its_run_type_and_refuses_an_unknown_one() -> None:
    from annotation_autopsy.model_answers import records as rec

    base: dict[str, Any] = dict.fromkeys(rec.RECORD_FIELDS)
    base.update(status="ok", record_version=rec.RECORD_VERSION)
    assert rec.new_record(**{**base, "run_type": "capability"})["run_type"] == "capability"
    assert rec.new_record(**{k: v for k, v in base.items() if k != "run_type"})["run_type"] == "dataset"
    with pytest.raises(rec.RecordError):
        rec.new_record(**{**base, "run_type": "other"})
    assert rec.runs_dir("capability") != rec.runs_dir("dataset")


# ---------------------------------------------------------------- the run type is a part of the cache key


def test_a_capability_answer_and_a_dataset_answer_never_share_a_cache_key(tmp_path: Path) -> None:
    from dataclasses import replace

    from annotation_autopsy.model_answers.cache import find_reusable
    from annotation_autopsy.model_answers.runner import cache_key_for, render_case

    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    stored = cap_records(root)
    plan = cap.prepare_capability(root, ls.PROVIDER, ls.MODEL, load_allowlists(root), cap.load_items(root, load_allowlists(root)))
    setup = plan.setups[2]  # emotion_labels
    case = plan.inputs[setup.task_type].cases[0]
    capability_key = cache_key_for(setup, case, render_case(setup, case))
    dataset_setup = replace(setup, run_type="dataset")  # the same inputs, prompt, Settings and schema
    dataset_key = cache_key_for(dataset_setup, case, render_case(dataset_setup, case))
    assert capability_key.run_type == "capability" and dataset_key.run_type == "dataset"
    assert {k: v for k, v in capability_key.as_dict().items() if k != "run_type"} == {k: v for k, v in dataset_key.as_dict().items() if k != "run_type"}
    assert capability_key.sha256() != dataset_key.sha256()
    always = lambda _: True  # noqa: E731
    # the capability record is a hit for the capability key and a miss for the dataset key
    assert find_reusable(stored, capability_key, case.case_key, always) is not None
    assert find_reusable(stored, dataset_key, case.case_key, always) is None
    # the reverse: a stored dataset record is a miss for the capability key
    as_dataset = [{**r, "run_type": "dataset", "cache_key": dataset_key.as_dict()} for r in stored if r["case_key"] == case.case_key]
    assert find_reusable(as_dataset, dataset_key, case.case_key, always) is not None
    assert find_reusable(as_dataset, capability_key, case.case_key, always) is None
    assert all(r["cache_key"]["run_type"] == "capability" for r in stored)


# ---------------------------------------------------------------- the approved local digest is a part of the cache key


def test_a_different_local_model_build_under_the_same_tag_never_shares_a_cache_key(tmp_path: Path) -> None:
    from dataclasses import replace

    from annotation_autopsy.model_answers.cache import find_reusable
    from annotation_autopsy.model_answers.runner import cache_key_for, render_case

    root = local_root(tmp_path)
    assert run_cap(root, FakeTransport(local_steps(answers_for_all_items())), "--live") == 0
    stored = cap_records(root)
    plan = cap.prepare_capability(root, ls.PROVIDER, ls.MODEL, load_allowlists(root), cap.load_items(root, load_allowlists(root)))
    setup = plan.setups[2]
    case = plan.inputs[setup.task_type].cases[0]
    assert setup.model_digest == ls.DIGEST
    key = cache_key_for(setup, case, render_case(setup, case))
    assert key.model_id == f"{ls.MODEL}@{ls.DIGEST}"
    other_build = replace(setup, model_digest=ls.DIGEST[:-1] + "9")  # the same tag, another build
    other_key = cache_key_for(other_build, case, render_case(other_build, case))
    assert key.sha256() != other_key.sha256()
    other_model = replace(setup, model_id="another-model:7b")
    assert cache_key_for(other_model, case, render_case(other_model, case)).sha256() != key.sha256()
    always = lambda _: True  # noqa: E731
    assert find_reusable(stored, key, case.case_key, always) is not None
    assert find_reusable(stored, other_key, case.case_key, always) is None


def test_an_external_provider_keeps_the_plain_model_id_in_the_cache_key(tmp_path: Path) -> None:
    from dataclasses import replace

    from annotation_autopsy.model_answers.runner import cache_key_for, render_case

    root = local_root(tmp_path)
    plan = cap.prepare_capability(root, ls.PROVIDER, ls.MODEL, load_allowlists(root), cap.load_items(root, load_allowlists(root)))
    setup = replace(plan.setups[2], model_digest="")
    case = plan.inputs[setup.task_type].cases[0]
    assert cache_key_for(setup, case, render_case(setup, case)).model_id == ls.MODEL


@pytest.mark.parametrize("finish", sorted(cap.CUT_OFF_REASONS))
def test_an_answer_cut_off_at_the_output_limit_is_counted_apart_from_a_malformed_one(finish: str) -> None:
    items = cap.load_items(REPO_ROOT, load_allowlists())
    ordered = sorted(items.items, key=lambda i: i.item_id)
    base = {"attempt": 1, "answer_presented": None, "returned_model_id": None, "provider_model_version": None}
    records = [
        {**base, "case_key": ordered[0].item_id, "status": "invalid", "finish_reason": finish},
        {**base, "case_key": ordered[1].item_id, "status": "invalid", "finish_reason": "stop"},
    ]
    results = [cap.item_result(item, records) for item in ordered[:2]]
    assert [r["first_response_finish_reason"] for r in results] == [finish, "stop"]
    assert sum(1 for r in results if r["first_response_finish_reason"] in cap.CUT_OFF_REASONS) == 1
    assert not results[0]["passed"] and not results[1]["passed"]


def test_the_cut_off_reasons_cover_every_provider_finish_reason_for_the_output_limit() -> None:
    assert cap.CUT_OFF_REASONS == {"max_output_tokens", "max_tokens", "MAX_TOKENS", "length"}
