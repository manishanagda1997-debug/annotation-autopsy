"""Run_Folder files, the two Stage 4 tables and the run summary (Requirement 7; P14 to P16, P20, P22).

The rows come from fake runs and from constructed records. Nothing is written outside a temporary tree.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import run_model_answers
from annotation_autopsy.ingest.study.tables import MODEL_EVALUATION_FIXED, MODEL_EXPLANATION_COLUMNS, read_table
from annotation_autopsy.model_answers import records as rec
from annotation_autopsy.model_answers.providers.fake import FakeTransport, http_error, success_response, timeout_failure
from annotation_autopsy.model_answers.records import RecordError, new_record
from annotation_autopsy.model_answers.run_summary import build_run_summary, list_hash
from tests.model_answers import run_support as rs
from tests.model_answers.canary_fixture import build_canary_root

TASK = "emotion_labels"
DATASET = "goemotions"
RUN_ID = "openai-goemotions-emotion_labels-001"
TABLES = f"data/processed/{DATASET}"


@pytest.fixture(autouse=True)
def _no_real_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_model_answers, "_real_transport", lambda: (_ for _ in ()).throw(AssertionError("real transport")))


def live_run(tmp_path: Path, *steps: Any) -> Path:
    root = rs.build_run_root(tmp_path)
    assert rs.run_script(root, TASK, FakeTransport(steps), "--live") == 0
    return root


def tables(root: Path) -> tuple[tuple[str, ...], list[tuple[Any, ...]], tuple[str, ...], list[tuple[Any, ...]]]:
    ev_cols, ev_rows = read_table(root / TABLES / rec.EVALUATION_TABLE)
    ex_cols, ex_rows = read_table(root / TABLES / rec.EXPLANATION_TABLE)
    return ev_cols, ev_rows, ex_cols, ex_rows


def _synthetic(provider: str, run: str, case: str, attempt: int = 1, status: str = "ok", **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = dict.fromkeys(rec.RECORD_FIELDS)
    base.update(
        record_version=rec.RECORD_VERSION, run_type="dataset", run_id=run, dataset_id=DATASET, task_type=TASK, case_key=case, attempt=attempt,
        provider=provider, requested_model_id="m", status=status, usage_missing=False, refusal=False, cost_usd=0.5,
        omitted_settings=[], schema_keywords_removed=[], settings={}, cache_key={}, validation_outcome="valid", validation_reason="",
        answer_original={"emotions": [], "rationale": "r"} if status == "ok" else None, rationale="r" if status == "ok" else None,
    )
    return {**base, **changes}


# ---------------------------------------------------------------- columns (P16)


def test_the_leading_columns_equal_those_of_the_study_tables() -> None:
    assert rec.EVALUATION_COLUMNS[: len(MODEL_EVALUATION_FIXED)] == MODEL_EVALUATION_FIXED
    assert rec.EXPLANATION_COLUMNS[: len(MODEL_EXPLANATION_COLUMNS)] == MODEL_EXPLANATION_COLUMNS
    assert len(set(rec.EVALUATION_COLUMNS)) == len(rec.EVALUATION_COLUMNS) and len(set(rec.EXPLANATION_COLUMNS)) == len(rec.EXPLANATION_COLUMNS)


def test_the_columns_are_those_of_the_design_in_order() -> None:
    assert rec.EVALUATION_COLUMNS == (
        "dataset_id", "evaluation_id", "model_id", "source_file", "task_id", "task_type",
        "provider", "requested_model_id", "returned_model_id", "provider_model_version",
        "template_version", "prompt_sha256", "schema_version", "settings_sha256", "presented_order",
        "answer_original_json", "answer_presented_json",
        "status", "validation_outcome", "validation_reason", "refusal",
        "run_id", "provider_request_id", "requested_at_utc", "client_observed_elapsed_ms",
        "input_tokens", "output_tokens", "reasoning_tokens", "usage_missing", "cost_usd", "price_record_sha256", "ledger_bucket",
        "attempt", "retry_reason", "error_class", "error_message_safe",
    )
    assert rec.EXPLANATION_COLUMNS[9:] == ("evaluation_id", "run_id", "attempt", "template_version", "prompt_sha256")


O6_COVERAGE = {
    "dataset": ("dataset_id",), "task": ("task_type",), "case": ("task_id",),
    "model identity": ("provider", "requested_model_id", "returned_model_id"), "model version": ("provider_model_version",),
    "prompt template version and hash": ("template_version", "prompt_sha256"),
    "answer": ("answer_original_json", "answer_presented_json"), "rationale": ("explanation_text",),
    "validation outcome": ("validation_outcome", "validation_reason"), "request ID": ("provider_request_id",),
    "timestamp": ("requested_at_utc",), "tokens": ("input_tokens", "output_tokens", "reasoning_tokens"), "cost": ("cost_usd",),
    "errors": ("error_class", "error_message_safe"), "retries": ("attempt", "retry_reason"),
}


def test_every_o6_item_maps_to_a_column() -> None:
    present = set(rec.EVALUATION_COLUMNS) | set(rec.EXPLANATION_COLUMNS)
    assert all(set(columns) <= present for columns in O6_COVERAGE.values())


def test_no_column_names_a_worker_or_a_rater_and_the_elapsed_time_is_client_observed() -> None:
    names = set(rec.EVALUATION_COLUMNS) | set(rec.EXPLANATION_COLUMNS) | set(rec.RECORD_FIELDS)
    assert not [n for n in names if "worker" in n or "rater" in n or "annotator" in n]
    assert "client_observed_elapsed_ms" in rec.EVALUATION_COLUMNS
    assert not [n for n in names if "latency" in n or "response_time" in n]  # P20


def test_no_output_file_of_a_run_names_an_unqualified_latency(tmp_path: Path) -> None:
    root = live_run(tmp_path, *rs.answer_responses(2))
    outputs = [p for p in root.rglob("*") if p.is_file() and (p.name.startswith("model_answers_") or p.name in ("run_records.jsonl", "ledger.jsonl") or p.parent.name == "summaries")]
    assert len(outputs) == 5
    for path in outputs:
        text = path.read_text(encoding="utf-8")
        assert "latency" not in text and "response_time" not in text, path
    assert "client_observed_elapsed_ms" in (root / "data/processed/model_runs" / RUN_ID / "run_records.jsonl").read_text(encoding="utf-8")


# ---------------------------------------------------------------- rows of a fake run (P22)


def test_evaluation_rows_hold_one_row_per_attempt_in_order(tmp_path: Path) -> None:
    root = live_run(tmp_path, timeout_failure(), success_response(rs.EMOTION_ANSWER), success_response(rs.EMOTION_ANSWER))
    columns, rows, *_ = tables(root)
    by_name = [dict(zip(columns, row, strict=True)) for row in rows]
    assert [(r["task_id"], r["attempt"], r["status"]) for r in by_name] == [("k1", "1", "error"), ("k1", "2", "ok"), ("k2", "1", "ok")]
    first, second, _ = by_name
    assert first["evaluation_id"] == f"{RUN_ID}|k1|1" and first["model_id"] == rs.MODEL == first["requested_model_id"]
    assert first["source_file"] == f"data/processed/model_runs/{RUN_ID}/run_records.jsonl"
    assert first["answer_original_json"] is None and first["answer_presented_json"] is None  # a failed attempt: Missing_Value
    assert first["error_class"] == "timeout" and first["client_observed_elapsed_ms"] is not None
    assert json.loads(second["answer_original_json"]) == rs.EMOTION_ANSWER and second["validation_outcome"] == "valid"
    assert second["retry_reason"] == "timeout" and second["ledger_bucket"] == "contingency" and second["refusal"] == "false"


def test_a_missing_value_is_an_unquoted_empty_field(tmp_path: Path) -> None:
    root = live_run(tmp_path, *rs.answer_responses(2))
    lines = (root / TABLES / rec.EVALUATION_TABLE).read_text(encoding="utf-8").splitlines()
    assert ",," in lines[1] and "\r" not in lines[1]  # presented_order and the version of the provider are Missing_Values


def test_every_explanation_row_links_to_exactly_one_evaluation_row_and_no_evaluation_row_has_two(tmp_path: Path) -> None:
    root = live_run(tmp_path, http_error(500), success_response(rs.EMOTION_ANSWER), success_response({"emotions": ["joy"], "rationale": "y" * 401}))
    ev_cols, ev_rows, ex_cols, ex_rows = tables(root)
    ids = [row[ev_cols.index("evaluation_id")] for row in ev_rows]
    links = [row[ex_cols.index("evaluation_id")] for row in ex_rows]
    assert len(set(ids)) == len(ids) and all(links.count(i) <= 1 and ids.count(i) == 1 for i in links)
    assert len(set(links)) == len(links) == 1  # only the valid answer carries a rationale
    row = dict(zip(ex_cols, ex_rows[0], strict=True))
    assert row["evaluation_id"] == f"{RUN_ID}|k1|2" and row["explanation_text"] == "A short reason."
    assert row["tied_to"] == "task" and row["response_ref"] is None and row["original_field_names"] == '{"explanation_text":"rationale"}'
    assert row["explanation_id"] == f"{RUN_ID}|k1|2|explanation" and row["model_id"] == rs.MODEL


def test_the_explanation_table_is_written_even_when_no_attempt_has_a_rationale(tmp_path: Path) -> None:
    root = live_run(tmp_path, success_response({"bad": 1}), success_response({"bad": 2}))
    _, _, _, ex_rows = tables(root)
    assert ex_rows == []


# ---------------------------------------------------------------- separation (P15) and no text in committed files (P14)


def test_model_rows_hold_no_worker_key_and_no_forbidden_value(tmp_path: Path) -> None:
    canaries = build_canary_root(tmp_path / "scratch")
    root = live_run(tmp_path, *rs.answer_responses(2))
    for path in (root / TABLES / rec.EVALUATION_TABLE, root / TABLES / rec.EXPLANATION_TABLE):
        text = path.read_text(encoding="utf-8")
        assert [c for c in canaries if c in text] == []
    ev_cols, *_ = tables(root)
    assert "worker_id" not in ev_cols


def test_nothing_with_dataset_text_is_written_to_a_committed_path(tmp_path: Path) -> None:
    root = live_run(tmp_path, *rs.answer_responses(2))
    committed = [root / "data/model_answers/ledger.jsonl", *(root / "data/model_answers/summaries").iterdir()]
    assert len(committed) == 2 and all(p.is_file() for p in committed)
    for path in committed:
        text = path.read_text(encoding="utf-8")
        assert "Fictional comment" not in text and "A short reason." not in text, path
    run_text = (root / "data/processed/model_runs" / RUN_ID / "case_inputs.jsonl").read_text(encoding="utf-8")
    assert "Fictional comment k1" in run_text  # the Run_Folder is where the text lives (git-ignored)


def test_the_run_folder_and_the_tables_are_in_git_ignored_paths() -> None:
    ignore = (rs.REPO_ROOT / ".gitignore").read_text(encoding="utf-8").replace("\\", "/")
    assert "data/processed/" in ignore
    assert rec.RUNS_DIR.startswith("data/processed/") and rec.table_folder(Path("."), "goemotions").as_posix().startswith("data/processed/")
    assert rec.table_folder(Path("."), "dices350").as_posix() == "data/processed/dices350"


def test_reasoning_content_stays_in_the_raw_response_only(tmp_path: Path) -> None:
    marker = "THINKING-MARKER-91ab"
    body = json.loads(success_response(rs.EMOTION_ANSWER).body)
    body["thinking"] = marker
    from annotation_autopsy.model_answers.providers.base import HttpResponse

    response = HttpResponse(200, success_response({}).headers, json.dumps(body).encode("utf-8"))
    root = live_run(tmp_path, response, response)
    raw = [p for p in (root / "data/processed/model_runs" / RUN_ID / "raw_responses").iterdir()]
    assert all(marker in p.read_text(encoding="utf-8") for p in raw)
    for other in [p for p in root.rglob("*") if p.is_file() and p not in raw and p.parent.name != "raw_responses"]:
        assert marker not in other.read_text(encoding="utf-8", errors="replace"), other


def test_tables_list_providers_in_alphabetical_order(tmp_path: Path) -> None:
    for provider, run in (("openai", "openai-r"), ("anthropic", "anthropic-r"), ("google", "google-r")):
        rec.append_record(tmp_path / rec.RUNS_DIR / run / rec.RECORDS_FILE, new_record(**_synthetic(provider, run, "k1")))
    rec.write_stage4_tables(tmp_path, DATASET)
    columns, rows = read_table(tmp_path / TABLES / rec.EVALUATION_TABLE)
    assert [row[columns.index("provider")] for row in rows] == ["anthropic", "google", "openai"]


def test_other_datasets_are_not_mixed_into_a_table(tmp_path: Path) -> None:
    rec.append_record(tmp_path / rec.RUNS_DIR / "a" / rec.RECORDS_FILE, new_record(**_synthetic("openai", "a", "k1")))
    rec.append_record(tmp_path / rec.RUNS_DIR / "b" / rec.RECORDS_FILE, new_record(**_synthetic("openai", "b", "k1", dataset_id="privacyalign")))
    assert [r["run_id"] for r in rec.collect_dataset_records(tmp_path, DATASET)] == ["a"]


# ---------------------------------------------------------------- records file


def test_a_record_needs_exactly_its_fields_and_a_known_status() -> None:
    values = _synthetic("openai", "r", "k1")
    assert set(new_record(**values)) == set(rec.RECORD_FIELDS)
    with pytest.raises(RecordError):
        new_record(**{k: v for k, v in values.items() if k != "case_key"})
    with pytest.raises(RecordError):
        new_record(**values, surprise=1)
    with pytest.raises(RecordError):
        new_record(**{**values, "status": "weird"})


def test_records_are_only_appended_and_a_second_attempt_is_a_second_record(tmp_path: Path) -> None:
    path = tmp_path / "run_records.jsonl"
    rec.append_record(path, new_record(**_synthetic("openai", "r", "k1", attempt=1)))
    first = path.read_bytes()
    rec.append_record(path, new_record(**_synthetic("openai", "r", "k1", attempt=2)))
    assert path.read_bytes().startswith(first)
    assert [r["attempt"] for r in rec.read_records(path)] == [1, 2]


@pytest.mark.parametrize("content", [b'{"a": 1}\n', b"not json\n", b'{"run_id": "r"', b"[]\n"])
def test_a_corrupt_or_incomplete_records_file_raises(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "run_records.jsonl"
    path.write_bytes(content)
    with pytest.raises(RecordError):
        rec.read_records(path)


def test_a_missing_or_empty_records_file_holds_no_records(tmp_path: Path) -> None:
    assert rec.read_records(tmp_path / "none.jsonl") == []
    (tmp_path / "empty.jsonl").write_bytes(b"")
    assert rec.read_records(tmp_path / "empty.jsonl") == []


def test_a_stored_file_is_never_overwritten_with_other_text(tmp_path: Path) -> None:
    assert rec.write_text_file(tmp_path, "sub/a.txt", "one") == "sub/a.txt"
    assert rec.write_text_file(tmp_path, "sub/a.txt", "one") == "sub/a.txt"  # the same text is accepted
    with pytest.raises(RecordError):
        rec.write_text_file(tmp_path, "sub/a.txt", "two")


def test_the_file_name_of_an_attempt_does_not_hold_the_case_key() -> None:
    slug = rec.attempt_slug("a/b: weird key", 2)
    assert "weird" not in slug and slug.isalnum() and slug != rec.attempt_slug("a/b: weird key", 3)


# ---------------------------------------------------------------- files are UTF-8 without a byte-order mark


def test_every_file_a_run_writes_is_utf8_without_a_byte_order_mark(tmp_path: Path) -> None:
    root = live_run(tmp_path, *rs.answer_responses(2))
    written = [p for p in root.rglob("*") if p.is_file() and ("model_runs" in p.parts or "summaries" in p.parts or p.name.startswith("model_answers_") or p.name == "ledger.jsonl")]
    assert len(written) > 8
    for path in written:
        data = path.read_bytes()
        assert not data.startswith(b"\xef\xbb\xbf"), path
        data.decode("utf-8")


# ---------------------------------------------------------------- the committed summary


def test_the_summary_holds_counts_and_hashes_and_no_text(tmp_path: Path) -> None:
    root = live_run(tmp_path, timeout_failure(), success_response(rs.EMOTION_ANSWER), success_response(rs.EMOTION_ANSWER, usage=(10, 5, 2)))
    summary = json.loads((root / f"data/model_answers/summaries/{RUN_ID}.json").read_text(encoding="utf-8"))
    assert summary["attempts"] == 3 and summary["status_counts"] == {"error": 1, "ok": 2}
    assert summary["error_class_counts"] == {"timeout": 1}
    assert summary["input_tokens_total"] == 110 and summary["output_tokens_total"] == 25 and summary["reasoning_tokens_total"] == 2
    assert summary["client_observed_elapsed_ms"]["count"] == 3 and summary["client_observed_elapsed_ms"]["median"] is not None
    assert summary["manifest_version"] == "m1" and summary["template_version"] == "v1" and len(summary["manifest_sha256"]) == 64
    assert len(summary["prompt_sha256_list_sha256"]) == 64 and len(summary["raw_response_sha256_list_sha256"]) == 64
    text = json.dumps(summary)
    assert "k1" not in text and "Fictional" not in text and "A short reason" not in text


def test_the_summary_is_reproducible_from_the_records(tmp_path: Path) -> None:
    root = live_run(tmp_path, *rs.answer_responses(2))
    records = rec.read_records(root / rec.records_path(Path("."), RUN_ID))
    kwargs: dict[str, Any] = dict(run_id=RUN_ID, manifest_sha256="0" * 64, manifest_version="m1", template_version="v1", cases_in_manifest=2)
    assert build_run_summary(records, **kwargs) == build_run_summary(list(records), **kwargs)
    assert list_hash(["b", "a"]) == list_hash(["a", "b"])


def test_an_empty_run_has_a_summary_with_no_elapsed_time() -> None:
    summary = build_run_summary([], run_id="r", manifest_sha256="0" * 64, manifest_version="m1", template_version="v1", cases_in_manifest=0)
    assert summary["attempts"] == 0 and summary["client_observed_elapsed_ms"]["median"] is None and summary["cost_usd_total"] == 0
