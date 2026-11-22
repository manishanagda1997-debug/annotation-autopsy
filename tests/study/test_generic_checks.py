"""Generic study checks and the catalogue runner (task 7.3: R6.8, R6.9, R10.1, R10.2, R10.11, R17.2, R20.18, R20.20)."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.checks import generic
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.checks.catalogue import run_catalogue
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.docs import DatasetRecord
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, StudyMapping
from annotation_autopsy.ingest.study.pinning import raw_root
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import RATINGS, Env, FileSpec, build_env, toy_files, toy_mapping

TIMING = [{"field": "secs", "meaning": "elapsed seconds", "unit": "s", "author_source": "paper table 1"}]
REASONS = [
    {"field": "instructions_ref", "reason": "not collected", "author_source": "paper section 2"},
    {"field": "label_type", "reason": "one label type only", "author_source": "paper section 2"},
]


def _record(**overrides: object) -> DatasetRecord:
    base: dict[str, object] = {"dataset_id": "toy", "timing": TIMING, "missing_reasons": REASONS}
    return fx.dataset_record(**{**base, **overrides})


def _ctx(env: Env, record: DatasetRecord | None = None, mapping: StudyMapping | None = None) -> StudyCheckContext:
    summary = env.load()
    return StudyCheckContext(
        env.dataset_id, record or _record(), env.scope, env.pin, mapping or env.mapping,
        raw_root(env.paths, env.dataset_id, env.pin), summary.output_dir,
    )


def _one(results: list[StudyCheckResult]) -> StudyCheckResult:
    assert len(results) == 1
    return results[0]


def test_full_run_on_the_fixture_has_no_failure(tmp_path: Path) -> None:
    ctx = _ctx(build_env(tmp_path))
    results = run_catalogue(generic.generic_specs(), ctx)
    assert [r.name for r in results] == [n for s in generic.generic_specs() for n in s.names]
    assert [r.name for r in results if r.status == "fail"] == []
    by_name = {r.name: r for r in results}
    assert by_name["rows.source_count"].status == "not_verifiable"
    assert by_name["worker_ids.counts"].observed["total_rows"] == 3  # type: ignore[index]


def test_a_raising_check_becomes_fail_and_the_run_continues(tmp_path: Path) -> None:
    def boom(ctx: StudyCheckContext) -> list[StudyCheckResult]:
        raise RuntimeError("broken check")

    ctx = _ctx(build_env(tmp_path))
    specs = (StudyCheckSpec(("test.boom",), ("10.1",), boom), *generic.generic_specs())
    results = run_catalogue(specs, ctx)
    assert results[0].name == "test.boom" and results[0].status == "fail"
    assert "broken check" in str(results[0].details)
    assert len(results) == 1 + len(generic.generic_specs())
    assert results[1].status == "pass"


def test_missing_counts_partial_fields(tmp_path: Path) -> None:
    result = _one(generic.check_missing_counts(_ctx(build_env(tmp_path))))
    assert result.status == "pass"
    assert result.observed == {"reason": 1, "timing_value": 1, "timing_unit": 1, "timing_meaning": 1}
    assert result.details["all_missing"] == ["instructions_ref", "label_type"]  # type: ignore[index]
    assert "task_type" in result.details["complete"]  # type: ignore[index]
    assert "reason" not in result.details["complete"] and "reason" not in result.details["all_missing"]  # type: ignore[index]


def test_all_missing_field_needs_reason(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    without = _one(generic.check_reason_recorded(_ctx(env, _record(missing_reasons=[REASONS[0]]))))
    assert without.status == "fail"
    assert without.details["fields_without_reason"] == ["label_type"]  # type: ignore[index]
    assert (without.expected, without.observed) == (2, 1)
    with_both = _one(generic.check_reason_recorded(_ctx(env)))
    assert with_both.status == "pass" and with_both.observed == 2


def test_source_rows_use_every_author_figure(tmp_path: Path) -> None:
    def figure(value: int, source: str) -> dict[str, object]:
        return {"figure_id": "source_rows", "value": value, "unit": "rows", "version": "v1",
                "author_source": source, "definition_status": "checked"}

    ctx = _ctx(build_env(tmp_path), _record(author_figures=[figure(5, "paper"), figure(6, "site")]))
    results = generic.check_source_row_count(ctx)
    assert [(r.status, r.expected, r.observed, r.author_sources) for r in results] == [
        ("pass", 5, 5, ("paper",)),
        ("fail", 6, 5, ("site",)),
    ]


def test_files_and_pins_fail_for_a_changed_or_missing_raw_file(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    ctx = _ctx(env)
    assert _one(generic.check_files_present(ctx)).status == "pass"
    assert _one(generic.check_pins_match(ctx)).status == "pass"
    raw = env.paths.raw_dir("toy") / "data" / "ratings.csv"
    raw.write_bytes(raw.read_bytes() + b"x")
    assert _one(generic.check_pins_match(ctx)).status == "fail"
    raw.unlink()
    assert _one(generic.check_files_present(ctx)).observed == 1
    assert _one(generic.check_files_present(ctx)).status == "fail"


def test_header_check_names_a_column_missing_from_the_mapping(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    group = env.mapping.groups["main"]
    short = StudyMapping("toy", {**env.mapping.groups, "main": GroupMapping("main", group.columns[:-1])}, env.mapping.linked_tables)
    assert _one(generic.check_headers(_ctx(env))).status == "pass"
    result = _one(generic.check_headers(_ctx(env, mapping=short)))
    assert result.status == "fail" and "ratings.csv" in str(result.details)


def test_timing_rules_pass_and_fail_without_a_record_entry(tmp_path: Path) -> None:
    env = build_env(tmp_path)
    assert _one(generic.check_timing_rules(_ctx(env))).status == "pass"
    result = _one(generic.check_timing_rules(_ctx(env, _record(timing=[]))))
    assert result.status == "fail" and result.observed == 2


def test_research_inconsistency_fails_the_check(tmp_path: Path) -> None:
    assert _one(generic.check_research_consistent(_ctx(build_env(tmp_path)))).status == "pass"
    files = toy_files(with_models=False)
    text = files[0].text.replace("w01,t2,qa,ans2,no,NA,NA,F", "w01,t2,qa,ans2,no,NA,NA,X")
    env = build_env(tmp_path / "bad", mapping=toy_mapping(with_models=False), files=[FileSpec(files[0].path, "main", text)])
    result = _one(generic.check_research_consistent(_ctx(env)))
    assert result.status == "fail" and result.observed == 1


def test_model_ids_that_are_worker_ids_fail(tmp_path: Path) -> None:
    assert _one(generic.check_model_rows_not_workers(_ctx(build_env(tmp_path)))).status == "pass"
    files = toy_files()
    files[1] = FileSpec(files[1].path, "model_evaluation", files[1].text.replace("gpt-x,t1", "w01,t1", 1))
    result = _one(generic.check_model_rows_not_workers(_ctx(build_env(tmp_path / "bad", files=files))))
    assert result.status == "fail" and result.observed == 1


EXTRA_ROWS = ' na ,t3,qa,ans4,None,reason,5,F,D-1,al,m4\n,t4,qa,ans5,yes,why,6,F,D-2,al,m5\n'


def test_worker_id_counts_and_suspicious_values(tmp_path: Path) -> None:
    files = toy_files(with_models=False)
    env = build_env(tmp_path, mapping=toy_mapping(with_models=False), files=[FileSpec(files[0].path, "main", RATINGS + EXTRA_ROWS)])
    ctx = _ctx(env)
    counts = _one(generic.check_worker_id_counts(ctx))
    assert counts.observed == {
        "total_rows": 5, "usable_rows": 4, "missing_rows": 1, "unique_usable_workers": 3,
        "included_rows": 4, "excluded_rows": 1,
    }
    found = {(w["column"], w["value"]): (w["count"], w["note"]) for w in generic.suspicious_value_counts(ctx.processed_dir)}
    assert found[("worker_id", " na ")] == (1, "not a Documented_Missing_Code; kept as a usable worker ID")
    assert found[("worker_id", "")] == (1, "kept unchanged and unusable as a worker ID")
    assert found[("label_value", "None")][0] == 1
    assert generic.shared_rows(ctx) == generic.shared_rows(ctx)  # unchanged, cached


def test_group_level_dataset_with_usable_worker_ids_fails(tmp_path: Path) -> None:
    record = _record(worker_id_basis=fx.group_level_basis_data())
    assert _one(generic.check_worker_id_counts(_ctx(build_env(tmp_path), record))).status == "fail"


def test_table_row_counts_match_the_loader(tmp_path: Path) -> None:
    ctx = _ctx(build_env(tmp_path))
    result = _one(generic.check_table_row_counts(ctx))
    assert result.status == "pass" and result.expected == result.observed
    (ctx.processed_dir / "shared_table.csv").write_text(
        (ctx.processed_dir / "shared_table.csv").read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8", newline="\n"
    )
    assert _one(generic.check_table_row_counts(ctx)).status == "fail"


@pytest.mark.parametrize("name", ["quality.model_rows_not_workers", "worker_ids.counts"])
def test_missing_load_checks_is_a_failed_check_not_a_crash(tmp_path: Path, name: str) -> None:
    ctx = _ctx(build_env(tmp_path))
    (ctx.processed_dir / "load_checks.json").unlink()
    ctx.cache.clear()
    spec = next(s for s in generic.generic_specs() if s.names == (name,))
    (result,) = run_catalogue([spec], ctx)
    assert result.status == "fail" and "load_checks.json" in str(result.details)
