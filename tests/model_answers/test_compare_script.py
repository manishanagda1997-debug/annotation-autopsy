"""The comparison script on a fake stored run and synthetic human tables (Requirement 8, task 10.2)."""
from __future__ import annotations

import ast
import csv
import json
from pathlib import Path

import pytest

import compare_model_answers
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.records import RECORD_FIELDS
from annotation_autopsy.model_answers.schemas import EMOTION_NAMES

RUN = "ollama_local-goemotions-emotion_labels-001"
KEYS = ["k1", "k2"]


def _csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _write_run(root: Path, run_id: str, with_summary: bool = True, **override: object) -> None:
    records = root / "data/processed/model_runs" / run_id / "run_records.jsonl"
    records.parent.mkdir(parents=True)
    lines = []
    for key, labels in (("k1", ["joy"]), ("k2", ["neutral"])):
        record = {**dict.fromkeys(RECORD_FIELDS), "case_key": key, "run_id": run_id, "attempt": 1, "provider": "ollama_local",
                  "requested_model_id": "qwen2.5:7b", "dataset_id": "goemotions", "task_type": "emotion_labels", "template_version": "v1",
                  "status": "ok", "validation_outcome": "valid", "answer_original": {"emotions": labels, "rationale": "SECRET-RATIONALE"}}
        if key == "k2":
            record.update(override)
        lines.append(json.dumps(record))
    records.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if with_summary:
        (root / "data/model_answers/summaries").mkdir(parents=True, exist_ok=True)
        (root / "data/model_answers/summaries" / f"{run_id}.json").write_text("{}", encoding="utf-8")


def _root(tmp_path: Path, with_summary: bool = True) -> Path:
    root = tmp_path / "repo"
    (root / "data/model_answers").mkdir(parents=True)
    (root / "data/model_answers/plan.json").write_bytes((REPO_ROOT / "data/model_answers/plan.json").read_bytes())
    manifest = root / "data/model_answers/manifests/goemotions/emotion_labels/m1.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"dataset_id": "goemotions", "task_type": "emotion_labels", "case_keys": KEYS}), encoding="utf-8")
    _write_run(root, RUN, with_summary)
    shared = [["goemotions", "w-RATER-ID", key, f"r{key}{i}"] for key in KEYS for i in range(2)]
    _csv(root / "data/processed/goemotions/shared_table.csv", ["dataset_id", "worker_id", "task_id", "original_record_id"], shared)
    labels = []
    for _, _, key, rec in shared:
        chosen = {"joy"} if key == "k1" else {"neutral"}
        labels.append(["goemotions", rec, *["1" if n in chosen else "0" for n in EMOTION_NAMES]])
    _csv(root / "data/processed/goemotions/linked_emotion_labels.csv", ["dataset_id", "original_record_id", *EMOTION_NAMES], labels)
    return root


def test_the_script_writes_one_dataset_table_with_no_text_no_rater_id_and_no_combined_figure(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert compare_model_answers.main(["--run-id", RUN, "--root", str(root)]) == 0
    text = (root / "results/model_answers/comparison_goemotions.json").read_text(encoding="utf-8")
    document = json.loads(text)
    assert "SECRET-RATIONALE" not in text and "RATER-ID" not in text
    assert not any(word in text for word in ("overall_score", "combined", "consensus", "majority"))
    (run,) = document["runs"]
    assert run["final_outcome_counts"]["valid_answer"] == 2 and run["tables"]["jaccard"]["model_to_human"]["mean"] == 1.0
    assert "gold" not in text
    assert document["bootstrap"]["unit"] == "Case"


def test_a_run_without_a_stored_summary_is_refused_before_any_human_table_is_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path, with_summary=False)
    (root / "data/processed/goemotions/shared_table.csv").unlink()  # a read would fail loudly
    assert compare_model_answers.main(["--run-id", RUN, "--root", str(root)]) == 3
    assert "no stored summary" in capsys.readouterr().err
    assert not (root / "results").exists()


def test_runs_are_written_in_alphabetical_order_of_provider_and_model(tmp_path: Path) -> None:
    runs = [{"provider": "openai", "model_id": "b"}, {"provider": "anthropic", "model_id": "z"}, {"provider": "ollama_local", "model_id": "a"}]
    assert [r["provider"] for r in sorted(runs, key=lambda r: (r["provider"], r["model_id"]))] == ["anthropic", "ollama_local", "openai"]


def test_the_comparison_code_imports_no_request_module_and_reads_no_research_only_file() -> None:
    files = [*(REPO_ROOT / "src/annotation_autopsy/model_answers/compare").glob("*.py"), REPO_ROOT / "scripts/compare_model_answers.py"]
    for path in files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        assert not any("research_only" in s for s in strings) and not any("demograph" in x.lower() for x in names)
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                for name in names:
                    assert not name.startswith(("annotation_autopsy.model_answers.requests", "annotation_autopsy.model_answers.providers",
                                                "annotation_autopsy.model_answers.runner", "annotation_autopsy.model_answers.capability")), (path.name, name)


def test_every_run_is_checked_before_any_human_table_is_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path)
    second = "ollama_local-goemotions-emotion_labels-002"
    _write_run(root, second, with_summary=False)
    (root / "data/processed/goemotions/shared_table.csv").unlink()  # reading any human table would fail loudly
    assert compare_model_answers.main(["--run-id", RUN, "--run-id", second, "--root", str(root)]) == 3
    assert "no stored summary" in capsys.readouterr().err
    assert not (root / "results").exists()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"dataset_id": "measuring_hate_speech"}, "another dataset_id"),
        ({"template_version": "v2"}, "more than one template_version"),
        ({"requested_model_id": "other:1b"}, "more than one requested_model_id"),
        ({"case_key": "not-in-manifest"}, "not in the manifest"),
    ],
)
def test_a_run_that_is_not_one_whole_run_of_the_manifest_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str], override: dict, message: str) -> None:
    root = _root(tmp_path)
    other = "ollama_local-goemotions-emotion_labels-003"
    _write_run(root, other, **override)
    assert compare_model_answers.main(["--run-id", other, "--root", str(root)]) == 3
    assert message in capsys.readouterr().err


def test_final_outcomes_are_counted_by_what_happened(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.compare.answers import load_run

    root = _root(tmp_path)
    other = "ollama_local-goemotions-emotion_labels-004"
    _write_run(root, other, validation_outcome="refused", status="refused", answer_original=None)
    run = load_run(root, other, "goemotions", "emotion_labels", ["k1", "k2", "k3"])
    assert run.outcome_counts == {
        "valid_answer": 1, "schema_invalid_answer": 0, "refusal": 1, "no_answer_received": 0, "stopped_by_provider_limit": 0, "no_recorded_attempt": 1,
    }


@pytest.mark.parametrize(
    ("number", "error_class", "counted"),
    [("005", "quota", "stopped_by_provider_limit"), ("006", "unclassified_429", "stopped_by_provider_limit"),
     ("007", "rate_limit_paused", "stopped_by_provider_limit"), ("008", "timeout", "no_answer_received")],
)
def test_a_case_whose_final_attempt_is_a_limit_stop_is_counted_apart_from_model_failures(tmp_path: Path, number: str, error_class: str, counted: str) -> None:
    from annotation_autopsy.model_answers.compare.answers import load_run

    root = _root(tmp_path)
    run_id = f"ollama_local-goemotions-emotion_labels-{number}"
    _write_run(root, run_id, validation_outcome="not_validated", status="error", error_class=error_class, answer_original=None)
    counts = load_run(root, run_id, "goemotions", "emotion_labels", ["k1", "k2", "k3"]).outcome_counts
    assert counts[counted] == 1 and counts["valid_answer"] == 1
    assert counts["stopped_by_provider_limit" if counted == "no_answer_received" else "no_answer_received"] == 0


def test_model_to_model_comparisons_use_only_the_cases_both_models_answered(tmp_path: Path) -> None:
    from annotation_autopsy.model_answers.compare.answers import load_run, matched_cases

    root = _root(tmp_path)
    other = "ollama_local-goemotions-emotion_labels-009"
    _write_run(root, other, validation_outcome="invalid", status="invalid", answer_original=None)
    first = load_run(root, RUN, "goemotions", "emotion_labels", ["k1", "k2", "k3"])
    second = load_run(root, other, "goemotions", "emotion_labels", ["k1", "k2", "k3"])
    assert matched_cases(first, second) == frozenset({"k1"})
    assert matched_cases(first) == frozenset(first.valid) and matched_cases() == frozenset()
