"""Working report writer of the study checks (task 7.4: R10.9, R10.10, R20.20)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks import generic
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.checks.catalogue import (
    render_working_markdown,
    run_catalogue,
    working_exit_code,
    working_report_paths,
    write_working_report,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import RATINGS, FileSpec, build_env, toy_files, toy_mapping

REPO = Path(__file__).resolve().parents[2]
EXTRA_ROWS = ' na ,t3,qa,ans4,None,reason,5,F,D-1,al,m4\n,t4,qa,ans5,yes,why,6,F,D-2,al,m5\n'
TIMING = [{"field": "secs", "meaning": "elapsed seconds", "unit": "s", "author_source": "paper table 1"}]


def _result(name: str, status: str, details: object = None) -> StudyCheckResult:
    reason = "No published figure exists for this check." if status == "not_verifiable" else None
    return StudyCheckResult(name, ("10.9",), status, 3, 4, details, ("src",), reason)  # type: ignore[arg-type]


def _failing_run(tmp_path: Path) -> tuple[list[StudyCheckResult], StudyCheckContext]:
    files = toy_files(with_models=False)
    env = build_env(tmp_path, mapping=toy_mapping(with_models=False), files=[FileSpec(files[0].path, "main", RATINGS + EXTRA_ROWS)])
    summary = env.load()
    record = fx.dataset_record(dataset_id="toy", timing=TIMING, missing_reasons=[])  # no reasons: a check fails
    ctx = StudyCheckContext(env.dataset_id, record, env.scope, env.pin, env.mapping,
                            raw_root(env.paths, env.dataset_id, env.pin), summary.output_dir)

    def boom(_: StudyCheckContext) -> list[StudyCheckResult]:
        raise RuntimeError("row w01 exploded")

    results = run_catalogue((*generic.generic_specs(), StudyCheckSpec(("test.boom",), ("10.5",), boom)), ctx)
    return results, ctx


def test_report_is_complete_when_checks_fail_and_holds_row_level_details(tmp_path: Path) -> None:
    results, ctx = _failing_run(tmp_path)
    assert {r.name for r in results if r.status == "fail"} == {"missing.reason_recorded", "test.boom"}
    json_path, md_path = working_report_paths(StudyPaths(tmp_path), "toy")
    warnings = generic.suspicious_value_counts(ctx.processed_dir)
    write_working_report(results, json_path, md_path, warnings)
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert [c["name"] for c in data["checks"]] == [r.name for r in results]
    assert data["summary"]["fail"] == 2 and data["summary"]["total"] == len(results)
    assert "row w01 exploded" in json_path.read_text(encoding="utf-8")
    markdown = md_path.read_text(encoding="utf-8")
    assert "### missing.reason_recorded (fail)" in markdown and "label_type" in markdown
    assert json_path.parent == tmp_path / "data" / "processed" / "toy"


def test_warnings_count_suspicious_values_and_change_no_cell(tmp_path: Path) -> None:
    results, ctx = _failing_run(tmp_path)
    before = {p.name: p.read_bytes() for p in ctx.processed_dir.glob("*.csv")}
    json_path, md_path = working_report_paths(StudyPaths(tmp_path), "toy")
    write_working_report(results, json_path, md_path, generic.suspicious_value_counts(ctx.processed_dir))
    found = json.loads(json_path.read_text(encoding="utf-8"))["warnings"]["suspicious_missing_code_values"]
    keyed = {(w["table"], w["column"], w["value"]): w["count"] for w in found}
    assert keyed[("shared_table", "worker_id", " na ")] == 1
    assert keyed[("shared_table", "worker_id", "")] == 1
    assert keyed[("shared_table", "label_value", "None")] == 1
    assert "## Warnings" in md_path.read_text(encoding="utf-8")
    assert {p.name: p.read_bytes() for p in ctx.processed_dir.glob("*.csv")} == before


def test_report_has_no_timestamp_and_reruns_give_identical_bytes(tmp_path: Path) -> None:
    results, _ = _failing_run(tmp_path)
    json_path, md_path = working_report_paths(StudyPaths(tmp_path), "toy")
    write_working_report(results, json_path, md_path)
    first = (json_path.read_bytes(), md_path.read_bytes())
    write_working_report(results, json_path, md_path)
    assert (json_path.read_bytes(), md_path.read_bytes()) == first
    text = (first[0] + first[1]).decode("utf-8")
    assert not re.search(r"\d{4}-\d{2}-\d{2}", text) and "validated_at" not in text
    assert b"\r" not in first[0] + first[1] and not first[0].startswith(b"\xef\xbb\xbf")


def test_exit_code_rule() -> None:
    assert working_exit_code([_result("a.one", "pass"), _result("a.two", "fail")], []) == 1
    assert working_exit_code([_result("a.one", "fail")], ["refused"]) == 1
    assert working_exit_code([_result("a.one", "pass"), _result("a.two", "not_verifiable")], ["refused"]) == 3
    assert working_exit_code([_result("a.one", "reported_difference")], []) == 0


def test_markdown_lists_details_of_checks_that_did_not_pass() -> None:
    ok, other = _result("a.ok", "pass", {"hidden": "x"}), _result("a.nv", "not_verifiable", {"note": "x"})
    markdown = render_working_markdown([ok, other])
    assert "### a.nv (not_verifiable)" in markdown and "- reason: \"No published figure exists for this check.\"" in markdown
    assert "### a.ok" not in markdown


def test_working_report_is_never_written_to_the_evidence_folder(tmp_path: Path) -> None:
    folder = tmp_path / "results" / "study_datasets_validation"
    with pytest.raises(ValueError, match="never written"):
        write_working_report([_result("a.ok", "pass")], folder / "x.json", folder / "x.md")
    assert not folder.exists()


def test_working_report_location_is_gitignored() -> None:
    lines = [ln.strip() for ln in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "data/processed/" in lines
    assert not any("study_datasets_validation" in ln for ln in lines)
