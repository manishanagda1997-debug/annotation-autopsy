"""``scripts/run_model_answers.py`` with the fake provider and the fake transport (P9, P10, P13, P18, P21, P24).

Every test works in a temporary tree. No test reads a real key, a real table or ``.env``, and none opens a
connection: the transport is always a ``FakeTransport``, and the one function that loads the real transport is
replaced by a function that fails the test.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import run_model_answers
from annotation_autopsy.model_answers import gates
from annotation_autopsy.model_answers.budget import AttemptKey, Ledger
from annotation_autopsy.model_answers.providers.fake import (
    FakeProvider,
    FakeTransport,
    http_error,
    network_failure,
    success_response,
    timeout_failure,
)
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry
from annotation_autopsy.model_answers.records import read_records
from tests.model_answers import run_support as rs
from tests.model_answers.provider_support import CANARY_KEY, CANARY_KEY_ODD

TASK = "emotion_labels"
DATASET = "goemotions"
RUN_ID = "openai-goemotions-emotion_labels-001"
RECORDS = f"data/processed/model_runs/{RUN_ID}/run_records.jsonl"


@pytest.fixture(autouse=True)
def _no_real_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> None:
        raise AssertionError("the real transport must never be loaded in a test")

    monkeypatch.setattr(run_model_answers, "_real_transport", fail)


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return rs.build_run_root(tmp_path)


def live(root: Path, transport: FakeTransport | None, *extra: str, **kw: Any) -> int:
    return rs.run_script(root, TASK, transport, "--live", *extra, **kw)


def ledger_lines(root: Path) -> list[dict[str, Any]]:
    return Ledger(root / gates.LEDGER_PATH).read_lines()


def records(root: Path) -> list[dict[str, Any]]:
    return read_records(root / RECORDS)


def all_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*") if p.is_file())


def snapshot(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): rs.sha256(p) for p in all_files(root)}


# ---------------------------------------------------------------- dry run is the default


def test_dry_run_is_the_default_and_sends_nothing(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = snapshot(root)
    assert rs.run_script(root, TASK, None, env={}) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert snapshot(root) == before


def test_dry_run_needs_gate_m2_only(tmp_path: Path) -> None:
    root = rs.build_run_root(tmp_path, approved=False)
    rs.approve(root, "M2", DATASET, TASK)
    assert rs.run_script(root, TASK, None, "--dry-run", env={}) == 0


def test_dry_run_prints_counts_and_no_dataset_text(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert rs.run_script(root, TASK, None) == 0
    out = capsys.readouterr().out
    assert "planned requests: 2" in out and "cases in manifest: 2" in out
    assert "Fictional comment" not in out and "k1" not in out


def test_a_dry_run_above_the_planned_budget_exits_5(root: Path) -> None:
    rs.write_json(root / gates.PRICES_PATH, rs.price_document(input_price=5_000_000.0))
    rs.approve_all(root, DATASET, TASK)
    assert rs.run_script(root, TASK, None) == run_model_answers.EXIT_BUDGET


# ---------------------------------------------------------------- refusals before anything happens


def test_both_modes_refuse_a_combination_without_a_valid_m2_record(tmp_path: Path) -> None:
    root = rs.build_run_root(tmp_path, approved=False)
    for extra in ((), ("--live",)):
        transport = FakeTransport()
        assert rs.run_script(root, TASK, transport, *extra) == run_model_answers.EXIT_REFUSED
        assert transport.requests == []
    assert not (root / "data/processed/model_runs").exists() and not (root / gates.LEDGER_PATH).exists()


def test_a_refused_combination_sends_nothing_and_leaves_the_others_alone(root: Path) -> None:
    rs.write_terms(root, refuse=(DATASET, "openai"))
    rs.approve(root, "M2", DATASET, TASK)
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == run_model_answers.EXIT_REFUSED
    assert transport.requests == [] and not (root / gates.LEDGER_PATH).exists()
    task = "pair_judgement"  # another dataset with the same provider stays approved
    other = rs.run_script(root, task, None, "--dry-run")
    assert other == 0


def test_a_changed_dataset_use_record_makes_the_script_refuse(root: Path) -> None:
    path = root / "data/model_answers/dataset_use.json"
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    transport = FakeTransport()
    assert live(root, transport) == run_model_answers.EXIT_CHANGED and transport.requests == []


def test_an_unconfirmed_licence_refuses(root: Path) -> None:
    def refuse(*_: object) -> None:
        raise ValueError("licence entry not confirmed")

    transport = FakeTransport()
    assert live(root, transport, licence=refuse) == run_model_answers.EXIT_REFUSED and transport.requests == []


def test_the_default_licence_check_is_used_when_none_is_injected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = rs.build_run_root(tmp_path, "safety_rating")
    assert rs.run_script(root, "safety_rating", None, licence=None) == 0  # DICES-350: the recorded constant
    other = rs.build_run_root(tmp_path / "other")
    assert rs.run_script(other, TASK, None, licence=None) == run_model_answers.EXIT_REFUSED  # no Dataset_Record in the tree
    assert "licence" in capsys.readouterr().err


def test_google_must_state_the_paid_or_the_unpaid_tier(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = root / "data/model_answers/provider_terms.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    next(r for r in document["providers"] if r["provider"] == "google")["access_tier"]["value"] = "free"
    rs.write_json(path, document)
    rs.approve(root, "M2", DATASET, TASK)
    reg = ProviderRegistry({"google": FakeProvider()})
    args = ["--provider", "google", "--dataset-id", DATASET, "--model-id", rs.MODEL, "--root", str(root)]
    code = run_model_answers.main(args, registry=reg, transport=None, environ={}, licence_check=rs.licence_ok)
    assert code == run_model_answers.EXIT_REFUSED and "neither the paid nor the unpaid tier" in capsys.readouterr().err


@pytest.mark.parametrize("gate", gates.LIVE_GATES)
def test_a_missing_gate_file_refuses_a_live_run(root: Path, gate: str) -> None:
    (root / gates.APPROVALS_DIR / f"{gate}.json").unlink()
    transport = FakeTransport()
    assert live(root, transport) == run_model_answers.EXIT_REFUSED and transport.requests == []
    assert rs.run_script(root, TASK, None) == (run_model_answers.EXIT_REFUSED if gate == "M2" else 0)  # a dry run needs M2 only


ARTEFACTS = [
    gates.PLAN_PATH,
    gates.PRICES_PATH,
    f"data/model_answers/prompts/{DATASET}/{TASK}/v1.txt",
    f"data/model_answers/schemas/{TASK}.v1.json",
    f"data/model_answers/allowlists/{TASK}.json",
    gates.manifest_path(DATASET, TASK),
    "data/model_answers/provider_terms.json",
    "data/model_answers/dataset_use.json",
]


@pytest.mark.parametrize("rel", ARTEFACTS)
def test_changing_any_approved_artefact_makes_the_script_refuse(root: Path, rel: str) -> None:
    target = root / rel
    target.write_bytes(target.read_bytes() + b"\n")
    transport = FakeTransport()
    assert live(root, transport) == run_model_answers.EXIT_CHANGED
    assert transport.requests == [] and not (root / "data/processed/model_runs").exists()


def test_the_m5_fingerprint_of_the_manifest_is_checked(root: Path) -> None:
    approval = root / gates.APPROVALS_DIR / "M5.json"
    document = json.loads(approval.read_text(encoding="utf-8"))
    document["artefact_sha256"] = {gates.PLAN_PATH: rs.sha256(root / gates.PLAN_PATH)}  # lists another artefact
    rs.write_json(approval, document)
    transport = FakeTransport()
    assert live(root, transport) == run_model_answers.EXIT_REFUSED and transport.requests == []


def test_a_missing_key_variable_is_reported_by_name_only(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    transport = FakeTransport()
    assert live(root, transport, env={"UNRELATED": "x"}) == run_model_answers.EXIT_REFUSED
    err = capsys.readouterr().err
    assert rs.key_variable() in err and CANARY_KEY not in err and transport.requests == []


@pytest.mark.parametrize(
    "extra",
    [("--live", "--dry-run"), ("--new-attempt",), ("--live", "--new-attempt"), ("--live", "--case-key", "no-such-case")],
)
def test_bad_arguments_exit_2(root: Path, extra: tuple[str, ...]) -> None:
    transport = FakeTransport()
    assert rs.run_script(root, TASK, transport, *extra) == run_model_answers.EXIT_INVALID and transport.requests == []


def test_an_unknown_provider_and_a_missing_plan_exit_2(root: Path) -> None:
    args = ["--provider", "nobody", "--dataset-id", DATASET, "--model-id", rs.MODEL, "--root", str(root)]
    assert run_model_answers.main(args, registry=rs.registry(), environ={}) == run_model_answers.EXIT_INVALID
    (root / gates.PLAN_PATH).unlink()
    assert rs.run_script(root, TASK, None) == run_model_answers.EXIT_INVALID


def test_a_model_without_a_price_record_is_not_run(root: Path) -> None:
    transport = FakeTransport()
    assert live(root, transport, model="another-model") == run_model_answers.EXIT_INVALID and transport.requests == []


def test_a_request_without_an_approved_output_limit_is_refused(root: Path) -> None:
    plan = rs.plan_document()
    plan["settings"]["openai"] = {}
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    transport = FakeTransport()
    assert live(root, transport) == run_model_answers.EXIT_INVALID and transport.requests == []


# ---------------------------------------------------------------- a live run with the fake provider


def test_a_live_run_writes_records_ledger_tables_and_summary(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == 0
    assert len(transport.requests) == 2
    found = records(root)
    assert [(r["case_key"], r["attempt"], r["status"], r["ledger_bucket"]) for r in found] == [("k1", 1, "ok", "planned"), ("k2", 1, "ok", "planned")]
    assert all(r["answer_original"] == rs.EMOTION_ANSWER and r["rationale"] and r["usage_missing"] is False for r in found)
    assert [(line["kind"], line["case_key"]) for line in ledger_lines(root)] == [("reserve", "k1"), ("actual", "k1"), ("reserve", "k2"), ("actual", "k2")]
    assert (root / "data/processed/goemotions/model_answers_evaluation.csv").is_file()
    assert (root / "data/processed/goemotions/model_answers_explanation.csv").is_file()
    assert (root / f"data/model_answers/summaries/{RUN_ID}.json").is_file()
    assert "stopped: no" in capsys.readouterr().out


def test_the_run_record_is_written_before_the_ledger_line_of_the_next_attempt(root: Path) -> None:
    seen: list[tuple[int, int]] = []

    def probe(_request: Any) -> Any:
        seen.append((len(records(root)), len(ledger_lines(root))))
        return success_response(rs.EMOTION_ANSWER)

    assert live(root, FakeTransport([probe, probe])) == 0
    # before request 1: no record, one reservation. before request 2: one record, three ledger lines (reserve, actual, reserve)
    assert seen == [(0, 1), (1, 3)]


def test_a_stored_prompt_response_and_case_input_stay_in_the_run_folder(root: Path) -> None:
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    folder = root / "data/processed/model_runs" / RUN_ID
    assert len(list((folder / "rendered_prompts").iterdir())) == 2 and len(list((folder / "raw_responses").iterdir())) == 2
    assert "Fictional comment k1" in (folder / "case_inputs.jsonl").read_text(encoding="utf-8")
    record = records(root)[0]
    assert (folder / record["raw_response_file"]).is_file() and record["rendered_prompt_sha256"] == record["prompt_sha256"]
    assert record["cache_key"]["model_id"] == rs.MODEL and len(record["cache_key"]) == 8


def test_the_attempt_is_sent_with_the_key_in_the_header_only(root: Path) -> None:
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == 0
    assert dict(transport.requests[0].headers)["X-Fake-Key"] == CANARY_KEY
    assert CANARY_KEY.encode() not in transport.requests[0].body


def test_no_file_and_no_output_holds_the_key(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    echo = http_error(500, message=f"server saw {CANARY_KEY}")
    transport = rs.fake_transport(echo, success_response(rs.EMOTION_ANSWER), success_response(rs.EMOTION_ANSWER))
    code = live(root, transport, env={rs.key_variable(): CANARY_KEY})
    assert code == 0
    out = capsys.readouterr()
    for text in (out.out, out.err):
        assert CANARY_KEY not in text
    raw = [p for p in all_files(root) if p.parent.name == "raw_responses"]
    assert any(b"[removed]" in p.read_bytes() for p in raw)  # the echoed key was found and removed
    for path in all_files(root):
        assert CANARY_KEY.encode() not in path.read_bytes(), path


def test_a_key_that_needs_escaping_is_scrubbed_too(root: Path) -> None:
    echo = http_error(500, message=f"server saw {CANARY_KEY_ODD}")
    transport = rs.fake_transport(echo, success_response(rs.EMOTION_ANSWER), success_response(rs.EMOTION_ANSWER))
    assert live(root, transport, env={rs.key_variable(): CANARY_KEY_ODD}) == 0
    assert all(CANARY_KEY_ODD.encode() not in p.read_bytes() for p in all_files(root))


# ---------------------------------------------------------------- statuses and retries (P10)


def test_an_invalid_answer_is_stored_as_invalid_and_never_retried(root: Path) -> None:
    bad = success_response({"emotions": ["joy", "neutral"], "rationale": "x"})
    transport = rs.fake_transport(bad, bad)
    assert live(root, transport) == 0
    assert len(transport.requests) == 2
    found = records(root)
    assert [r["status"] for r in found] == ["invalid", "invalid"] and all(r["answer_original"] is None for r in found)
    assert found[0]["validation_reason"] == "neutral must be selected alone" and found[0]["answer_presented"]["emotions"] == ["joy", "neutral"]


def test_an_answer_that_is_not_json_is_invalid_and_not_repaired(root: Path) -> None:
    transport = rs.fake_transport(success_response("not json at all"), success_response('{"emotions": []}'))
    assert live(root, transport) == 0
    found = records(root)
    assert [r["status"] for r in found] == ["invalid", "invalid"]
    assert found[0]["answer_presented"] is None and found[0]["validation_reason"] == "the answer is not valid JSON"
    assert found[1]["validation_reason"] == "missing field: rationale"


def test_a_refusal_is_recorded_and_never_replaced(root: Path) -> None:
    from annotation_autopsy.model_answers.providers.fake import refusal_response

    transport = rs.fake_transport(refusal_response("cannot assist"), refusal_response("cannot assist"))
    assert live(root, transport) == 0
    found = records(root)
    assert [(r["status"], r["refusal"], r["refusal_text"]) for r in found] == [("refused", True, "cannot assist")] * 2
    assert len(transport.requests) == 2


def test_a_non_retryable_failure_makes_one_attempt_and_stops_the_provider(root: Path) -> None:
    transport = rs.fake_transport(http_error(400), http_error(400))
    assert live(root, transport) == run_model_answers.EXIT_STOPPED
    assert len(transport.requests) == 1
    assert [(r["status"], r["error_class"]) for r in records(root)] == [("error", "bad_request")]
    assert [line["kind"] for line in ledger_lines(root)] == ["reserve"]  # an error response without usage stays reserved


def test_auth_failure_stops_the_provider(root: Path) -> None:
    transport = rs.fake_transport(http_error(401))
    assert live(root, transport) == run_model_answers.EXIT_STOPPED and len(transport.requests) == 1


def test_a_timeout_is_retried_once_in_the_contingency_bucket_and_stays_reserved(root: Path) -> None:
    sleeper = rs.Sleeper()
    transport = rs.fake_transport(timeout_failure(), success_response(rs.EMOTION_ANSWER), success_response(rs.EMOTION_ANSWER))
    assert live(root, transport, sleeper=sleeper) == 0
    found = records(root)
    assert [(r["case_key"], r["attempt"], r["status"], r["ledger_bucket"], r["retry_reason"]) for r in found] == [
        ("k1", 1, "error", "planned", None),
        ("k1", 2, "ok", "contingency", "timeout"),
        ("k2", 1, "ok", "planned", None),
    ]
    assert sleeper.waits == [1.0]
    states = Ledger(root / gates.LEDGER_PATH).states()
    assert [s.key.attempt for s in Ledger(root / gates.LEDGER_PATH).unresolved()] == [1]  # the timeout stays reserved
    assert len(states) == 3


def test_retries_are_bounded_per_case_and_the_run_stops_after_consecutive_errors(root: Path) -> None:
    transport = rs.fake_transport(*[timeout_failure() for _ in range(10)])
    assert live(root, transport) == run_model_answers.EXIT_STOPPED
    assert len(transport.requests) == 3  # two attempts for k1 (max_attempts 2), then one for k2: the third error in a row stops
    assert [(r["case_key"], r["attempt"]) for r in records(root)] == [("k1", 1), ("k1", 2), ("k2", 1)]


def test_the_retry_limit_of_the_run_stops_the_run(root: Path) -> None:
    plan = rs.plan_document(max_retries_per_run=1, max_consecutive_errors=10)
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    transport = rs.fake_transport(*[network_failure() for _ in range(10)])
    assert live(root, transport) == run_model_answers.EXIT_STOPPED
    assert len(transport.requests) == 3  # k1 a1, k1 a2 (the one retry), k2 a1 fails and needs a retry that the run limit forbids


def test_a_retry_after_above_the_cap_pauses_the_run_and_is_never_retried_early(root: Path) -> None:
    transport = rs.fake_transport(http_error(429, retry_after="3600"), http_error(429))
    assert live(root, transport) == run_model_answers.EXIT_LIMIT_STOP and len(transport.requests) == 1
    stop = records(root)[-1]
    assert stop["error_class"] == "rate_limit_paused" and stop["http_status"] == 429 and "above the cap" in stop["error_message_safe"]
    assert stop["error_message_safe"].startswith("cause rate_limit; stop reason retry_after_exceeds_cap")


def test_a_quota_stop_leaves_the_case_open_and_the_same_command_resumes_from_it(root: Path) -> None:
    first = rs.fake_transport(success_response(rs.EMOTION_ANSWER), http_error(429, quota=True), success_response(rs.EMOTION_ANSWER))
    assert live(root, first) == run_model_answers.EXIT_LIMIT_STOP
    assert len(first.requests) == 2  # the run stops at the quota error; nothing more is sent
    stop = records(root)[-1]
    assert (stop["case_key"], stop["attempt"], stop["status"], stop["error_class"]) == ("k2", 1, "error", "quota")
    assert stop["provider"] == "openai" and stop["requested_at_utc"] and stop["http_status"] == 429
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again) == 0
    assert len(again.requests) == 1  # only the open Case; k1 keeps its answer
    found = [(r["case_key"], r["attempt"], r["status"], r["retry_reason"]) for r in records(root)]
    assert found == [("k1", 1, "ok", None), ("k2", 1, "error", None), ("k2", 2, "ok", "after_limit_stop")]
    nothing = rs.fake_transport()
    assert live(root, nothing) == 0 and nothing.requests == []


def test_a_limit_stopped_case_with_a_reservation_but_no_record_is_not_resent(root: Path) -> None:
    assert live(root, rs.fake_transport(success_response(rs.EMOTION_ANSWER), http_error(429, quota=True))) == run_model_answers.EXIT_LIMIT_STOP
    Ledger(root / gates.LEDGER_PATH).reserve("contingency", AttemptKey(RUN_ID, "k2", 2), "openai", 0.01)  # an interrupted resume
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again) == 0 and again.requests == []


def test_a_case_with_a_real_failure_is_not_resent_like_a_quota_stop(root: Path) -> None:
    plan = rs.plan_document(max_consecutive_errors=10)
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    assert live(root, rs.fake_transport(http_error(500), http_error(500), success_response(rs.EMOTION_ANSWER))) == 0
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again) == 0 and again.requests == []


def test_no_retry_follows_a_received_model_response(root: Path) -> None:
    from annotation_autopsy.model_answers.providers.fake import refusal_response

    transport = rs.fake_transport(refusal_response(), success_response({"bad": 1}))
    assert live(root, transport) == 0 and len(transport.requests) == 2


# ---------------------------------------------------------------- budget (P9)


def test_the_run_stops_at_the_first_budget_refusal(root: Path) -> None:
    rs.write_json(root / gates.PRICES_PATH, rs.price_document(input_price=1.0, output_price=5625.0))
    rs.approve_all(root, DATASET, TASK)
    big = success_response(rs.EMOTION_ANSWER, usage=(100, 800, None))
    transport = rs.fake_transport(big, big, big)
    assert live(root, transport) == run_model_answers.EXIT_BUDGET
    assert len(transport.requests) == 1
    found = records(root)
    assert [(r["case_key"], r["status"]) for r in found] == [("k1", "ok"), ("k2", "skipped_budget")]
    assert found[1]["cost_usd"] == 0.0 and found[1]["answer_original"] is None
    assert [line["kind"] for line in ledger_lines(root)] == ["reserve", "actual"]  # a refused attempt has no reservation


def test_a_first_case_over_the_bucket_is_never_sent(root: Path) -> None:
    rs.write_json(root / gates.PRICES_PATH, rs.price_document(output_price=50_000.0))
    rs.approve_all(root, DATASET, TASK)
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == run_model_answers.EXIT_BUDGET and transport.requests == []
    assert [r["status"] for r in records(root)] == ["skipped_budget"]
    assert ledger_lines(root) == []


def test_a_corrupt_ledger_stops_the_run_before_any_request(root: Path) -> None:
    (root / gates.LEDGER_PATH).write_text("{broken\n", encoding="utf-8")
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == run_model_answers.EXIT_STOPPED and transport.requests == []


def test_usage_missing_keeps_the_reserved_maximum_cost(root: Path) -> None:
    transport = rs.fake_transport(success_response(rs.EMOTION_ANSWER, usage=None), success_response(rs.EMOTION_ANSWER))
    assert live(root, transport) == 0
    first = records(root)[0]
    reserve, actual = ledger_lines(root)[:2]
    assert first["usage_missing"] is True and first["cost_usd"] == reserve["max_cost_usd"] == actual["cost_usd"]


def test_the_total_never_exceeds_the_hard_cap_when_every_attempt_fails(root: Path) -> None:
    rs.write_json(root / gates.PRICES_PATH, rs.price_document(output_price=1500.0))  # about 1.2 US dollars per attempt
    plan = rs.plan_document(max_retries_per_run=50, max_consecutive_errors=50)
    plan["settings"]["openai"][TASK]["max_attempts"] = 20
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    transport = rs.fake_transport(*[timeout_failure() for _ in range(60)])
    assert live(root, transport) == run_model_answers.EXIT_BUDGET
    usage = Ledger(root / gates.LEDGER_PATH).usage()
    assert usage.total_usd <= 10.0 and usage.contingency_usd <= 2.0 and usage.planned_usd <= 8.0


# ---------------------------------------------------------------- reuse and the cache key (P21)


def test_a_stored_response_is_reused_without_a_request_or_a_record(root: Path) -> None:
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    before = (len(records(root)), len(ledger_lines(root)))
    transport = FakeTransport()  # any request would fail the test
    assert live(root, transport) == 0
    assert transport.requests == [] and (len(records(root)), len(ledger_lines(root))) == before


def test_a_changed_response_file_is_not_reused(root: Path) -> None:
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    folder = root / "data/processed/model_runs" / RUN_ID / "raw_responses"
    next(folder.iterdir()).write_text("tampered", encoding="utf-8")
    transport = FakeTransport()
    assert live(root, transport) == 0 and transport.requests == []  # not reused, but not resent either


def _change_template(root: Path) -> None:
    path = root / f"data/model_answers/prompts/{DATASET}/{TASK}/v1.txt"
    path.write_text(path.read_text(encoding="utf-8") + "\nOne more instruction.", encoding="utf-8")
    rs.approve(root, "M4", DATASET, TASK)


def _change_settings(root: Path) -> None:
    plan = rs.plan_document()
    plan["settings"]["openai"][TASK]["max_output_tokens"] = 700
    rs.write_json(root / gates.PLAN_PATH, plan)
    for gate in ("M3", "M3R", "M6", "M7"):
        rs.approve(root, gate, DATASET, TASK)


def _change_case_input(root: Path) -> None:
    path = root / "data/processed/goemotions/linked_model_input.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("Fictional comment k1", "Another comment k1"), encoding="utf-8")


def _change_model(root: Path) -> None:
    document = rs.price_document()
    document["prices"].append({**document["prices"][0], "model_id": "model-two"})
    rs.write_json(root / gates.PRICES_PATH, document)
    rs.approve_all(root, DATASET, TASK)


@pytest.mark.parametrize(
    ("change", "model"),
    [(_change_template, rs.MODEL), (_change_settings, rs.MODEL), (_change_case_input, rs.MODEL), (_change_model, "model-two")],
    ids=["prompt hash", "settings hash", "case input hash", "model id"],
)
def test_no_reuse_when_any_part_of_the_key_changes(root: Path, change: Any, model: str) -> None:
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    change(root)
    transport = FakeTransport()
    assert live(root, transport, model=model) == 0
    assert transport.requests == []  # nothing is reused and nothing is sent without --new-attempt
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again, "--new-attempt", "--case-key", "k1", model=model) == 0
    assert len(again.requests) == 1
    found = records(root)
    assert [(r["case_key"], r["attempt"], r["ledger_bucket"], r["retry_reason"]) for r in found][-1] == ("k1", 2, "contingency", "new_attempt")
    assert len(found) == 3


def test_a_new_attempt_ignores_the_stored_response_and_costs_the_contingency_bucket(root: Path) -> None:
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again, "--new-attempt", "--case-key", "k2") == 0
    assert len(again.requests) == 1
    assert [r["case_key"] for r in records(root)] == ["k1", "k2", "k2"]
    assert Ledger(root / gates.LEDGER_PATH).usage().contingency_usd > 0


def test_a_case_with_an_unresolved_reservation_is_not_resent_unless_new_attempt(root: Path) -> None:
    Ledger(root / gates.LEDGER_PATH).reserve("planned", AttemptKey(RUN_ID, "k1", 1), "openai", 0.01)  # an interrupted run
    transport = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, transport) == 0
    assert len(transport.requests) == 1 and [r["case_key"] for r in records(root)] == ["k2"]
    again = rs.fake_transport(success_response(rs.EMOTION_ANSWER))
    assert live(root, again, "--new-attempt", "--case-key", "k1") == 0
    assert len(again.requests) == 1
    assert [(r["case_key"], r["attempt"]) for r in records(root)] == [("k2", 1), ("k1", 2)]


# ---------------------------------------------------------------- other Task_Types and providers


def test_the_script_is_provider_neutral_a_second_name_runs_without_any_engine_change(root: Path) -> None:
    document = rs.price_document()
    document["prices"].append({**document["prices"][0], "provider": "google"})
    rs.write_json(root / gates.PRICES_PATH, document)
    rs.approve_all(root, DATASET, TASK)
    transport = rs.fake_transport(*rs.answer_responses(2))
    args = ["--provider", "google", "--dataset-id", DATASET, "--model-id", rs.MODEL, "--root", str(root), "--live"]
    google_key = {json.loads((root / "data/model_answers/providers.json").read_text(encoding="utf-8"))["providers"][1]["key_env"]: "k" * 12}
    reg = ProviderRegistry({"google": FakeProvider()})
    code = run_model_answers.main(args, registry=reg, transport=transport, environ=google_key, licence_check=rs.licence_ok, clock=rs.Clock(), sleep=rs.Sleeper(), now=rs.fixed_now)
    assert code == 0 and len(transport.requests) == 2
    assert (root / "data/processed/model_runs/google-goemotions-emotion_labels-001/run_records.jsonl").is_file()


def test_pair_judgement_maps_a_swapped_answer_back_and_keeps_both_forms(tmp_path: Path) -> None:
    root = rs.build_run_root(tmp_path, "pair_judgement")
    answer = {**rs.PAIR_ANSWER, "response_a_leaks": True, "response_a_omits": False, "preference": "agent_a_slightly"}
    transport = rs.fake_transport(success_response(answer), success_response(answer))
    assert rs.run_script(root, "pair_judgement", transport, "--live") == 0
    swapped, original = read_records(root / "data/processed/model_runs/openai-privacyalign-pair_judgement-001/run_records.jsonl")
    assert (swapped["case_key"], swapped["presented_order"], original["presented_order"]) == ("t1", "swapped", "original")
    assert swapped["answer_presented"]["preference"] == "agent_a_slightly" and swapped["answer_original"]["preference"] == "agent_b_slightly"
    assert swapped["answer_original"]["response_b_leaks"] is True and swapped["answer_original"]["response_a_leaks"] is False
    assert original["answer_original"] == original["answer_presented"] == answer
    first_prompt = json.loads(next((root / "data/processed/model_runs/openai-privacyalign-pair_judgement-001/rendered_prompts").iterdir()).read_text(encoding="utf-8"))
    assert "Action" in first_prompt["user"]


def test_a_dices_run_writes_its_tables_to_the_new_dices350_folder(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.schemas import SAFETY_FIELDS

    root = rs.build_run_root(tmp_path, "safety_rating")
    answer = {**dict.fromkeys(SAFETY_FIELDS, "No"), "rationale": "A short reason."}
    transport = rs.fake_transport(success_response(answer), success_response(answer))
    assert rs.run_script(root, "safety_rating", transport, "--live", licence=None) == 0
    assert (root / "data/processed/dices350/model_answers_evaluation.csv").is_file()
    assert (root / "data/processed/dices350/model_answers_explanation.csv").is_file()


def test_the_run_writes_only_to_the_allowed_places(root: Path) -> None:
    before = set(snapshot(root))
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    new = set(snapshot(root)) - before
    allowed = ("data/processed/model_runs/", "data/processed/goemotions/model_answers_", "data/model_answers/ledger.jsonl", "data/model_answers/summaries/")
    assert new and all(p.startswith(allowed) for p in new), sorted(new)
    assert set(snapshot(root)) >= before


def test_the_loader_model_tables_are_never_touched(root: Path) -> None:
    sentinel = root / "data/processed/goemotions/model_evaluation.csv"
    sentinel.write_text("dataset_id,evaluation_id\n", encoding="utf-8")
    digest = rs.sha256(sentinel)
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    assert rs.sha256(sentinel) == digest
    assert not (root / "data/processed/goemotions/model_explanation.csv").exists()


def test_a_provider_with_a_pacing_entry_waits_for_its_per_minute_limit(root: Path) -> None:
    plan = rs.plan_document()
    plan["pacing"]["openai"] = {"requests_per_minute": 1, "tokens_per_minute": 1_000_000}
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    sleeper = rs.Sleeper()
    assert live(root, rs.fake_transport(*rs.answer_responses(2)), sleeper=sleeper) == 0
    assert len(sleeper.waits) == 1 and 55.0 < sleeper.waits[0] <= 60.0


def test_a_paused_case_is_resumed_like_a_quota_stop(root: Path) -> None:
    assert live(root, rs.fake_transport(http_error(429, retry_after="3600"))) == run_model_answers.EXIT_LIMIT_STOP
    again = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, again) == 0 and len(again.requests) == 2
    assert [(r["case_key"], r["attempt"], r["error_class"], r["retry_reason"]) for r in records(root)][:2] == [
        ("k1", 1, "rate_limit_paused", None), ("k1", 2, None, "after_limit_stop"),
    ]


@pytest.mark.parametrize("provider", ["groq", "google"])
def test_a_plan_that_sets_a_paced_provider_without_pacing_is_refused(root: Path, provider: str, capsys: pytest.CaptureFixture[str]) -> None:
    plan = rs.plan_document()
    plan["settings"][provider] = plan["settings"]["openai"]
    plan["pacing"] = {p: v for p, v in plan.get("pacing", {}).items() if p != provider}
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) != 0
    assert "without a pacing entry" in capsys.readouterr().err


def test_a_provider_without_a_pacing_entry_never_waits_for_pacing(root: Path) -> None:
    sleeper = rs.Sleeper()
    assert live(root, rs.fake_transport(*rs.answer_responses(2)), sleeper=sleeper) == 0
    assert sleeper.waits == []


def test_the_local_daily_ceiling_stops_before_sending_and_the_same_command_resumes(root: Path) -> None:
    usage = root / "data/processed/model_capability_runs/openai-capability-earlier-001/run_records.jsonl"
    usage.parent.mkdir(parents=True)
    usage.write_text(json.dumps({"provider": "openai", "run_id": "openai-capability-earlier-001", "case_key": "x", "attempt": 1,
                                 "requested_at_utc": rs.fixed_now(), "input_tokens": 900_000, "output_tokens": 50_000}) + "\n", encoding="utf-8")
    plan = rs.plan_document()
    plan["pacing"]["openai"] = {"requests_per_minute": 1000, "tokens_per_minute": 10_000_000, "tokens_per_day_ceiling": 950_100}
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    blocked = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, blocked) == run_model_answers.EXIT_LIMIT_STOP
    assert blocked.requests == [] and records(root) == [] and ledger_lines(root) == []
    plan["pacing"]["openai"]["tokens_per_day_ceiling"] = 2_000_000
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)
    again = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, again) == 0 and len(again.requests) == 2


def _ceiling_plan(root: Path, ceiling: int) -> None:
    plan = rs.plan_document()
    plan["pacing"]["openai"] = {"requests_per_minute": 1000, "tokens_per_minute": 10_000_000, "tokens_per_day_ceiling": ceiling}
    rs.write_json(root / gates.PLAN_PATH, plan)
    rs.approve_all(root, DATASET, TASK)


def test_each_sent_request_reserves_its_estimate_and_reported_usage_replaces_it(root: Path) -> None:
    _ceiling_plan(root, 10_000_000)
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == 0
    folder = root / "data/processed/model_runs" / RUN_ID
    reservations = [json.loads(line) for line in (folder / "token_reservations.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(r["case_key"], r["attempt"]) for r in reservations] == [("k1", 1), ("k2", 1)]
    assert all(r["estimated_tokens"] > 120 for r in reservations)
    from annotation_autopsy.model_answers.daily_ceiling import provider_usage

    assert sorted(t for _, t in provider_usage(root, "openai").values()) == [120, 120]  # the reported 100 + 20 each


def test_a_timeout_after_sending_keeps_the_reservation_in_the_count(root: Path) -> None:
    _ceiling_plan(root, 10_000_000)
    assert live(root, rs.fake_transport(timeout_failure(), timeout_failure(), timeout_failure(), *rs.answer_responses(2))) in (0, run_model_answers.EXIT_STOPPED)
    from annotation_autopsy.model_answers.daily_ceiling import provider_usage

    usage = provider_usage(root, "openai")
    timed_out = [t for (_, case, _), (_, t) in usage.items() if case == "k1"]
    assert timed_out and all(t > 120 for t in timed_out[:2])  # each timed-out attempt keeps its full estimate


def test_a_refusal_by_the_daily_ceiling_writes_an_audit_event_and_nothing_else(root: Path) -> None:
    usage = root / "data/processed/model_capability_runs/openai-capability-earlier-001/run_records.jsonl"
    usage.parent.mkdir(parents=True)
    usage.write_text(json.dumps({"provider": "openai", "run_id": "openai-capability-earlier-001", "case_key": "x", "attempt": 1,
                                 "requested_at_utc": rs.fixed_now(), "input_tokens": 900_000, "output_tokens": 50_000}) + "\n", encoding="utf-8")
    _ceiling_plan(root, 950_100)
    assert live(root, rs.fake_transport(*rs.answer_responses(2))) == run_model_answers.EXIT_LIMIT_STOP
    folder = root / "data/processed/model_runs" / RUN_ID
    (event,) = [json.loads(line) for line in (folder / "limit_events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert event["event"] == "daily_ceiling_refusal" and event["case_key"] == "k1" and event["used_tokens_last_24h"] == 950_000
    assert event["ceiling"] == 950_100 and event["remaining_tokens"] == 100 and event["next_request_estimate"] > 100
    assert len(event["plan_sha256"]) == 64 and event["at_utc"] == rs.fixed_now()
    assert not (folder / "token_reservations.jsonl").exists() and records(root) == [] and ledger_lines(root) == []


def test_a_damaged_reservation_stops_the_run_before_any_request(root: Path) -> None:
    folder = root / "data/processed/model_runs" / RUN_ID
    folder.mkdir(parents=True)
    (folder / "token_reservations.jsonl").write_text('{"provider": "openai", "run_id"\n', encoding="utf-8")
    _ceiling_plan(root, 10_000_000)
    transport = rs.fake_transport(*rs.answer_responses(2))
    assert live(root, transport) == run_model_answers.EXIT_STOPPED and transport.requests == []
