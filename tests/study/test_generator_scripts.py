"""Tests of the three generator scripts (task 8.14): sample_study, sample_study_workers, split_study.

Synthetic roots only. Git is a fake that serves a canned porcelain text and a fixed revision, and the
clock is fixed, so no real repository, real data or network is used. Both routes are tested for the worker
files and the split. A group-level dataset writes no worker file and no split file.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import sample_study
import sample_study_workers
import split_study
from annotation_autopsy.ingest.study import generation
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, SamplingPlan, SplitPlan, read_document, write_document
from annotation_autopsy.ingest.study.field_mapping import LinkedTableSpec
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, linked_columns, write_table
from tests.fixtures import study_synthetic as fx
from tests.support.study_mapping import make_column, make_mapping, render_mapping
from tests.support.study_pin_digest import data_with_digest

DS = "ds1"
GROUP_DS = "pa"
REV = "a" * 40
STATEMENT = "No usable individual worker IDs are available in the collected source files."
SAMPLING = "sampling-v1"
SPLIT = "split-v1"
NOW_TEXT = "2025-01-02T03:04:05Z"
# Exact worker ID texts kept as published: leading zeros, case, spaces and "NA"-like text.
WORKER_COUNTS = {" na ": 1, "wkr-006": 1, "007": 2, "WKR-003": 3, "wkr-002": 4, "wkr-001": 6}
ROUTES = ("hash_only", "committed")


def _now() -> datetime:
    return datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def clean_git(args: Any) -> str:
    return REV + "\n" if args[0] == "rev-parse" else ""


def dirty_git(status: str, path: str) -> Any:
    def git(args: Any) -> str:
        return REV + "\n" if args[0] == "rev-parse" else f"{status} {path}\0"

    return git


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def folder(root: Path, ds: str = DS) -> Path:
    return root / "data" / "study_datasets" / ds


def sampling_plan_path(ds: str = DS) -> str:
    return f"data/study_datasets/{ds}/plans/{SAMPLING}/sampling_plan.json"


def split_plan_path(ds: str = DS) -> str:
    return f"data/study_datasets/{ds}/plans/{SPLIT}/split_plan.json"


# ---------------------------------------------------------------- fixture root


def _shared_row(ds: str, worker: str | None, task: str, task_type: str, reason: str | None, index: int) -> tuple[str | None, ...]:
    values = {
        "dataset_id": ds, "dataset_version": "v1", "worker_id": worker, "task_id": task, "task_type": task_type,
        "label_type": "label", "label_value": "1", "reason": reason, "original_record_id": f"r{index}",
    }
    return tuple(values.get(c) for c in SHARED_COLUMNS)


def _worker_rows() -> list[tuple[str | None, str]]:
    rows: list[tuple[str | None, str]] = [(w, f"t{j:02d}") for w, n in WORKER_COUNTS.items() for j in range(n)]
    return [*rows, (None, "t06"), ("   ", "t07")]


def _record(ds: str, route: str, licence: str, group_level: bool, figures: list[dict[str, Any]] | None = None) -> DatasetRecord:
    entry = fx.licence_entry_data(status=licence, permits_redistribution=True)
    if group_level:
        basis: dict[str, Any] = fx.group_level_basis_data()
    elif route == "committed":
        approval = {"by": "owner", "date": "d", "acknowledges_ids_not_anonymous": True, "acknowledges_stable_ids_link_records": True}
        basis = fx.worker_id_basis_data(
            route="committed", owner_approval=approval, id_classification="pseudonymous", committed_route_justification="specific reason"
        )
    else:
        basis = fx.worker_id_basis_data(route="hash_only")
    extra: dict[str, Any] = {} if figures is None else {"author_figures": figures}
    return fx.dataset_record(dataset_id=ds, licence_entries=[entry], worker_id_basis=basis, **extra)


RAW_PATH = "synthetic/file.csv"
RAW_BYTES = b"a,b\n1,2\n"


def raw_file(root: Path, ds: str = DS) -> Path:
    return root / "data" / "raw" / ds / RAW_PATH


def write_raw_environment(root: Path, ds: str = DS) -> None:
    """A Scope_Decision, an approved Pin_File and the one Raw_File they describe (for the verification rerun)."""
    study = folder(root, ds)
    target = raw_file(root, ds)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(RAW_BYTES)
    entry = fx.pin_entry_data(
        path=RAW_PATH, url="https://example.invalid/" + RAW_PATH, size=len(RAW_BYTES), sha256=hashlib.sha256(RAW_BYTES).hexdigest(),
        sha256_label="computed_by_download", url_check="no_query", revision=REV, identifiers=[], unclassified=[],
    )
    data = fx.pin_file_data(revision_kind="commit", revision=REV, manifest_format=None, entries=[entry])
    data["status"] = "approved"
    data["approval"] = {"by": "owner", "date": "2025-01-01", "approved_revision": REV, "confirmed_query_urls": []}
    write_document(study / "scope_decision.json", fx.scope_decision(files=[fx.scope_file_data(path=RAW_PATH)]))
    write_document(study / "pin_file.json", PinFile.model_validate(data_with_digest(data)))


def build_root(
    root: Path,
    *,
    ds: str = DS,
    route: str = "hash_only",
    licence: str = "confirmed",
    group_level: bool = False,
    figures: list[dict[str, Any]] | None = None,
) -> None:
    study = folder(root, ds)
    processed = root / "data" / "processed" / ds
    processed.mkdir(parents=True, exist_ok=True)
    write_document(study / "dataset_record.json", _record(ds, route, licence, group_level, figures))
    columns = [make_column("task_type")]
    tables = [LinkedTableSpec("split", "task")] if group_level else []
    (study / "field_mapping.md").write_bytes(render_mapping(make_mapping(columns, dataset_id=ds, tables=tables)).encode("utf-8"))
    if group_level:
        tasks = [f"tr{i}" for i in range(6)] + [f"te{i}" for i in range(4)]
        shared = [_shared_row(ds, None, t, "pair", "reason" if i == 0 else None, i) for i, t in enumerate(tasks)]
        write_table(processed / "linked_split.csv", linked_columns("task", ["author_split"]),
                    [(ds, t, "train" if t.startswith("tr") else "test") for t in tasks])
        task_plan = {"seed": 7, "sample_size": 4, "strata_fields": ["task_type"], "eligible_rule": {"require_fields": []},
                     "allocation": "equal", "development_splits": ["train"]}
        final = {"enabled": True, "final_splits": ["test"]}
    else:
        pairs = _worker_rows()
        shared = [
            _shared_row(ds, w, t, "a" if int(t[1:]) % 2 == 0 else "b", "because" if t in ("t00", "t01") else None, i)
            for i, (w, t) in enumerate(pairs)
        ]
        task_plan = {"seed": 11, "sample_size": 4, "strata_fields": ["task_type"], "eligible_rule": {"require_fields": []},
                     "allocation": "equal", "development_splits": []}
        final = {"enabled": False, "final_splits": []}
    write_table(processed / "shared_table.csv", SHARED_COLUMNS, shared)
    write_raw_environment(root, ds)
    (processed / "load_checks.json").write_text(json.dumps({"dataset_id": ds, "checks": [{"id": "raw_files_match_pin", "status": "pass"}]}) + "\n", encoding="utf-8", newline="\n")
    (processed / "validation_report.json").write_text(json.dumps({"checks": [{"name": "mapping.complete", "status": "pass"}]}) + "\n", encoding="utf-8", newline="\n")
    sampling = fx.sampling_plan(
        dataset_id=ds, plan_version=SAMPLING, task_sample=task_plan, final_comparison_sample=final,
        worker_sample={"seed": 5, "per_group": {"low": 1, "medium": 1, "high": 1}},
    )
    write_document(study / "plans" / SAMPLING / "sampling_plan.json", SamplingPlan.model_validate(sampling.model_dump(mode="json")))
    split = fx.split_plan(dataset_id=ds, plan_version=SPLIT, sampling_plan_version=SAMPLING, seed=9)
    write_document(study / "plans" / SPLIT / "split_plan.json", SplitPlan.model_validate(split.model_dump(mode="json")))


def args(root: Path, ds: str = DS, version: str = SAMPLING) -> list[str]:
    return ["--dataset-id", ds, "--plan-version", version, "--root", str(root)]


def run_sample(root: Path, git: Any = clean_git, ds: str = DS) -> int:
    return sample_study.main(args(root, ds), git=git, now=_now)


def run_workers(root: Path, git: Any = clean_git, ds: str = DS) -> int:
    return sample_study_workers.main(args(root, ds), git=git, now=_now)


def run_split(root: Path, git: Any = clean_git, ds: str = DS, version: str = SPLIT) -> int:
    return split_study.main(args(root, ds, version), git=git, now=_now)


def version_paths(root: Path, route: str, ds: str = DS) -> dict[str, Path]:
    """Where each file of the three generators goes under the route (R12.21, R14.13, R20.25)."""
    plans = folder(root, ds) / "plans"
    data = root / "data"
    committed = route == "committed"
    return {
        "task_sample": data / "samples" / ds / SAMPLING / "task_sample.json",
        "sample_record": plans / SAMPLING / "sample_generation_record.json",
        "worker_sample": (data / "samples" if committed else data / "processed") / ds / SAMPLING / "worker_sample.json",
        "worker_counts": (data / "samples" if committed else data / "processed") / ds / SAMPLING / "worker_counts.json",
        "worker_record": plans / SAMPLING / ("split_generation_record.json" if committed else "hash_record.json"),
        "split": (data / "cohorts" if committed else data / "processed") / ds / SPLIT / "worker_split.json",
        "split_record": plans / SPLIT / ("split_generation_record.json" if committed else "hash_record.json"),
    }


def assert_no_time_or_revision(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert REV not in text and NOW_TEXT not in text and "generated_at" not in text and "revision" not in text.lower()


# ---------------------------------------------------------------- task sample


@pytest.mark.parametrize("route", ROUTES)
def test_task_sample_both_routes(tmp_path: Path, route: str, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path, route=route)
    before = snapshot(tmp_path)
    assert run_sample(tmp_path) == 0
    paths = version_paths(tmp_path, route)
    added = set(snapshot(tmp_path)) - set(before)
    assert added == {p.relative_to(tmp_path).as_posix() for p in (paths["task_sample"], paths["sample_record"])}
    sample = json.loads(paths["task_sample"].read_text(encoding="utf-8"))
    assert sample["dataset_id"] == DS and sample["plan_version"] == SAMPLING and sample["seed"] == 11
    assert len(sample["plan_sha256"]) == 64 and sample["shortfalls"] == []
    assert {t["stratum"] for t in sample["tasks"]} == {"a", "b"} and len(sample["tasks"]) == 4
    assert all(set(t) == {"task_id", "stratum", "has_human_reason"} for t in sample["tasks"])
    text = paths["task_sample"].read_text(encoding="utf-8")
    assert not [w for w in WORKER_COUNTS if w in text]
    assert_no_time_or_revision(paths["task_sample"])
    record = json.loads(paths["sample_record"].read_text(encoding="utf-8"))
    assert record["generation_base_revision"] == REV and record["generated_at_utc"] == NOW_TEXT
    assert [e["file"] for e in record["entries"]] == ["task_sample.json"]
    assert "OK data/samples/ds1/sampling-v1/task_sample.json" in capsys.readouterr().out


def test_group_level_dataset_still_gets_a_task_sample_and_final_comparison(tmp_path: Path) -> None:
    build_root(tmp_path, ds=GROUP_DS, group_level=True)
    assert run_sample(tmp_path, ds=GROUP_DS) == 0
    base = tmp_path / "data" / "samples" / GROUP_DS / SAMPLING
    sample = json.loads((base / "task_sample.json").read_text(encoding="utf-8"))
    final = json.loads((base / "final_comparison_sample.json").read_text(encoding="utf-8"))
    assert {t["task_id"] for t in sample["tasks"]} <= {f"tr{i}" for i in range(6)}
    assert [i["task_id"] for i in final["items"]] == [f"te{i}" for i in range(4)] and final["item_count"] == 4
    assert not {t["task_id"] for t in sample["tasks"]} & {i["task_id"] for i in final["items"]}
    assert all(set(i) == {"task_id", "author_split", "has_human_reason"} and i["author_split"] == "test" for i in final["items"])
    for name in ("task_sample.json", "final_comparison_sample.json"):
        assert_no_time_or_revision(base / name)
    record = json.loads((folder(tmp_path, GROUP_DS) / "plans" / SAMPLING / "sample_generation_record.json").read_text(encoding="utf-8"))
    assert sorted(e["file"] for e in record["entries"]) == ["final_comparison_sample.json", "task_sample.json"]


# ---------------------------------------------------------------- author-reported test count (R10.6, R25.16)


def author_figure(value: int | float, source: str, **overrides: Any) -> dict[str, Any]:
    base = {
        "figure_id": "test_item_count", "value": value, "unit": "items", "version": "v-" + source,
        "author_source": source, "definition_status": "checked",
    }
    return {**base, **overrides}


def run_final(tmp_path: Path, figures: list[dict[str, Any]] | None, capsys: pytest.CaptureFixture[str]) -> tuple[dict[str, Any], str]:
    build_root(tmp_path, ds=GROUP_DS, group_level=True, figures=figures)
    assert run_sample(tmp_path, ds=GROUP_DS) == 0
    out = capsys.readouterr().out
    path = tmp_path / "data" / "samples" / GROUP_DS / SAMPLING / "final_comparison_sample.json"
    return json.loads(path.read_text(encoding="utf-8")), out


def assert_items_unchanged(final: dict[str, Any]) -> None:
    """The author figure never adds, removes or reorders an item."""
    assert [i["task_id"] for i in final["items"]] == [f"te{i}" for i in range(4)] and final["item_count"] == 4


def test_author_count_equal_to_generated_count(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    final, out = run_final(tmp_path, [author_figure(4, "paper-a", definition_status="definition_unchecked")], capsys)
    assert_items_unchanged(final)
    assert final["author_count_available"] is True
    assert final["author_count_comparisons"] == [
        {"author_source": "paper-a", "reported_value": 4, "unit": "items", "version": "v-paper-a",
         "definition_status": "definition_unchecked", "generated_count": 4, "matches": True}
    ]
    assert "author-reported test count 4 items" in out and "source paper-a) matches the generated count 4" in out


def test_author_count_different_from_generated_count(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    final, out = run_final(tmp_path, [author_figure(9, "paper-a")], capsys)
    assert_items_unchanged(final)  # a larger reported count adds no item
    [comparison] = final["author_count_comparisons"]
    assert comparison["reported_value"] == 9 and comparison["generated_count"] == 4 and comparison["matches"] is False
    assert "source paper-a) differs from the generated count 4" in out
    assert "author-reported test count 9 items" in out


def test_smaller_author_count_removes_no_item(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    final, _ = run_final(tmp_path, [author_figure(2, "paper-a")], capsys)
    assert_items_unchanged(final)
    assert final["author_count_comparisons"][0]["matches"] is False


def test_author_count_absent_is_reported_and_not_a_failure(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    final, out = run_final(tmp_path, None, capsys)  # the default record has only an unrelated figure
    assert_items_unchanged(final)
    assert final["author_count_available"] is False and final["author_count_comparisons"] == []
    assert "no author-reported test count is available" in out
    assert "differs" not in out and "matches" not in out


def test_two_author_counts_are_each_compared(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    figures = [author_figure(4, "paper-a"), author_figure(7, "paper-b", unit="rows", definition_status="definition_unchecked")]
    final, out = run_final(tmp_path, figures, capsys)
    assert_items_unchanged(final)
    assert final["author_count_available"] is True
    assert [(c["author_source"], c["reported_value"], c["matches"]) for c in final["author_count_comparisons"]] == [
        ("paper-a", 4, True), ("paper-b", 7, False)
    ]
    second = final["author_count_comparisons"][1]
    assert (second["unit"], second["version"], second["definition_status"]) == ("rows", "v-paper-b", "definition_unchecked")
    assert "source paper-a) matches" in out and "source paper-b) differs from" in out


def test_other_figures_are_not_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    final, out = run_final(tmp_path, [author_figure(4, "paper-a", figure_id="train_item_count")], capsys)
    assert final["author_count_available"] is False and "no author-reported test count is available" in out


def test_reported_test_count_option_is_removed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path, ds=GROUP_DS, group_level=True)
    before = snapshot(tmp_path)
    for extra in (["--reported-test-count", "4"], ["--reported-test-count=4"], ["--reported-test"] + ["4"]):
        assert sample_study.main([*args(tmp_path, GROUP_DS), *extra], git=clean_git, now=_now) == 2
        assert "unrecognized arguments" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- worker files


@pytest.mark.parametrize("route", ROUTES)
def test_worker_files_both_routes(tmp_path: Path, route: str) -> None:
    build_root(tmp_path, route=route)
    before = set(snapshot(tmp_path))
    assert run_workers(tmp_path) == 0
    paths = version_paths(tmp_path, route)
    added = set(snapshot(tmp_path)) - before
    assert added == {paths[k].relative_to(tmp_path).as_posix() for k in ("worker_sample", "worker_counts", "worker_record")}
    counts = json.loads(paths["worker_counts"].read_text(encoding="utf-8"))
    assert counts["dataset_id"] == DS and counts["seed"] == 5 and counts["plan_version"] == SAMPLING
    assert {r["worker_id"]: r["task_count"] for r in counts["rows"]} == WORKER_COUNTS
    assert all(set(r) == {"worker_id", "task_count"} for r in counts["rows"])
    sample = json.loads(paths["worker_sample"].read_text(encoding="utf-8"))
    members = {"low": {" na ", "wkr-006"}, "medium": {"007", "WKR-003"}, "high": {"wkr-002", "wkr-001"}}
    assert sorted(r["group"] for r in sample["rows"]) == ["high", "low", "medium"]
    assert all(r["worker_id"] in members[r["group"]] and r["task_count"] == WORKER_COUNTS[r["worker_id"]] for r in sample["rows"])
    assert all(set(r) == {"worker_id", "group", "task_count"} for r in sample["rows"])
    assert sample["counts"]["excluded_rows"] == 2 and sample["counts"]["workers"] == 6
    for key in ("worker_sample", "worker_counts"):
        assert_no_time_or_revision(paths[key])
    record = json.loads(paths["worker_record"].read_text(encoding="utf-8"))
    assert record["generation_base_revision"] == REV and sorted(e["file"] for e in record["entries"]) == ["worker_counts.json", "worker_sample.json"]
    if route == "hash_only":
        committed = [rel for rel in snapshot(tmp_path) if not rel.startswith("data/processed/")]
        assert committed and not [rel for rel in committed if "wkr-001" in (tmp_path / rel).read_text(encoding="utf-8")]
        assert not (tmp_path / "data" / "samples").exists()


@pytest.mark.parametrize("script", ["workers", "split"])
def test_group_level_dataset_prints_statement_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str], script: str) -> None:
    build_root(tmp_path, ds=GROUP_DS, group_level=True)
    before = snapshot(tmp_path)
    code = run_workers(tmp_path, ds=GROUP_DS) if script == "workers" else run_split(tmp_path, ds=GROUP_DS)
    out = capsys.readouterr()
    assert code == 0 and STATEMENT in out.out and out.err == ""
    if script == "split":
        assert "Group_Level_Dataset" in out.out
    assert snapshot(tmp_path) == before


def test_basis_with_no_usable_worker_id_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    shared = [
        tuple(None if c == "worker_id" else v for c, v in zip(SHARED_COLUMNS, row))
        for row in (_shared_row(DS, "x", f"t{i:02d}", "a", None, i) for i in range(4))
    ]
    write_table(tmp_path / "data" / "processed" / DS / "shared_table.csv", SHARED_COLUMNS, shared)
    before = snapshot(tmp_path)
    assert run_workers(tmp_path) == 0
    assert STATEMENT in capsys.readouterr().out and snapshot(tmp_path) == before


# ---------------------------------------------------------------- independence and no overwrite


@pytest.mark.parametrize("order", [("sample", "workers"), ("workers", "sample")])
def test_generators_are_independent_and_never_overwrite(tmp_path: Path, order: tuple[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    runners = {"sample": run_sample, "workers": run_workers}
    for name in order:
        assert runners[name](tmp_path) == 0
    capsys.readouterr()
    before = snapshot(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    owned = {"sample": ("task_sample", "sample_record"), "workers": ("worker_sample", "worker_counts", "worker_record")}
    for name, keys in owned.items():
        assert runners[name](tmp_path) == 3
        err = capsys.readouterr().err
        assert all(paths[k].relative_to(tmp_path).as_posix() in err for k in keys)
        assert snapshot(tmp_path) == before


def test_refusal_on_one_owned_path_names_it_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    paths["task_sample"].parent.mkdir(parents=True)
    paths["task_sample"].write_bytes(b"existing")
    before = snapshot(tmp_path)
    assert run_sample(tmp_path) == 3
    assert "data/samples/ds1/sampling-v1/task_sample.json" in capsys.readouterr().err
    assert snapshot(tmp_path) == before
    assert run_workers(tmp_path) == 0  # another generator's files do not block this one


# ---------------------------------------------------------------- dirty plan (R12.10, R12.19)


@pytest.mark.parametrize("status", [" M", "??", "M ", "A "])
def test_generator_refuses_dirty_plan(tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    before = snapshot(tmp_path)
    assert run_sample(tmp_path, git=dirty_git(status, sampling_plan_path())) == 3
    assert sampling_plan_path() in capsys.readouterr().err
    assert snapshot(tmp_path) == before and not (tmp_path / "data" / "samples").exists()
    assert run_workers(tmp_path, git=dirty_git(status, sampling_plan_path())) == 3
    assert sampling_plan_path() in capsys.readouterr().err
    assert snapshot(tmp_path) == before and not (tmp_path / "data" / "processed" / DS / SAMPLING).exists()


@pytest.mark.parametrize("status", [" M", "??"])
def test_split_refuses_dirty_plan(tmp_path: Path, status: str, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path, git=dirty_git(status, split_plan_path())) == 3
    assert split_plan_path() in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_generator_refuses_when_git_cannot_run(tmp_path: Path) -> None:
    build_root(tmp_path)
    before = snapshot(tmp_path)

    def broken(args: Any) -> str:
        raise OSError("no git")

    assert run_sample(tmp_path, git=broken) == 3
    assert snapshot(tmp_path) == before


def test_missing_plan_or_tables_is_exit_2_and_writes_nothing(tmp_path: Path) -> None:
    build_root(tmp_path)
    assert sample_study.main(args(tmp_path, DS, "sampling-v9"), git=clean_git, now=_now) == 2
    (tmp_path / "data" / "processed" / DS / "shared_table.csv").unlink()
    before = snapshot(tmp_path)
    assert run_sample(tmp_path) == 2 and run_workers(tmp_path) == 2
    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- split


@pytest.mark.parametrize("route", ROUTES)
def test_split_both_routes(tmp_path: Path, route: str) -> None:
    build_root(tmp_path, route=route)
    assert run_workers(tmp_path) == 0
    paths = version_paths(tmp_path, route)
    inputs = {k: paths[k].read_bytes() for k in ("worker_counts", "worker_sample", "worker_record")}
    before = set(snapshot(tmp_path))
    assert run_split(tmp_path) == 0
    assert set(snapshot(tmp_path)) - before == {paths[k].relative_to(tmp_path).as_posix() for k in ("split", "split_record")}
    assert {k: paths[k].read_bytes() for k in inputs} == inputs  # inputs untouched
    split = json.loads(paths["split"].read_text(encoding="utf-8"))
    sides = [w for g in split["groups"].values() for side in g.values() for w in side]
    assert sorted(sides) == sorted(WORKER_COUNTS) and len(set(sides)) == 6
    for group, sizes in split["group_sizes"].items():
        assert abs(sizes["development"] - sizes["evaluation"]) <= 1 and sizes["development"] + sizes["evaluation"] == 2
    assert split["row_counts"] == {"total": 19, "usable": 17, "unusable": 2, "unique_workers": 6, "included": 17, "excluded": 2}
    assert split["worker_count_file_sha256"] and split["sampling_plan_version"] == SAMPLING and split["seed"] == 9
    assert_no_time_or_revision(paths["split"])
    record = json.loads(paths["split_record"].read_text(encoding="utf-8"))
    assert [e["file"] for e in record["entries"]] == ["worker_split.json"] and record["plan_version"] == SPLIT
    if route == "hash_only":
        assert not (tmp_path / "data" / "cohorts").exists()


def test_split_never_overwrites_and_is_independent_of_worker_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0 and run_split(tmp_path) == 0
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 3
    paths = version_paths(tmp_path, "hash_only")
    err = capsys.readouterr().err
    assert paths["split"].relative_to(tmp_path).as_posix() in err and paths["split_record"].relative_to(tmp_path).as_posix() in err
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("name", ["dices350", "DICES350", " dices350 "])
def test_split_study_exits_3_for_dices350(tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]) -> None:
    before = snapshot(tmp_path)
    assert split_study.main(["--dataset-id", name, "--plan-version", SPLIT, "--root", str(tmp_path)], git=clean_git, now=_now) == 3
    assert "dices350" in capsys.readouterr().err
    assert snapshot(tmp_path) == before == {}


@pytest.mark.parametrize("damage", ["changed", "missing", "no_record"])
def test_split_refuses_a_bad_worker_count_file(tmp_path: Path, damage: str, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0
    paths = version_paths(tmp_path, "hash_only")
    if damage == "changed":
        paths["worker_counts"].write_bytes(paths["worker_counts"].read_bytes() + b" ")
    elif damage == "missing":
        paths["worker_counts"].unlink()
    else:
        paths["worker_record"].unlink()
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 4
    err = capsys.readouterr().err
    assert ("expected" in err and "observed" in err) if damage == "changed" else "missing" in err
    assert snapshot(tmp_path) == before


def test_split_refuses_unmet_conditions_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path, licence="unconfirmed")
    assert run_workers(tmp_path) == 0
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 3
    assert "Licence_Entry" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_split_refuses_a_results_file_for_the_dataset(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0
    results = tmp_path / "experiments" / "timing_analysis" / "results"
    results.mkdir(parents=True)
    (results / "ds1_summary.csv").write_bytes(b"x")
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 3
    assert "ds1_summary.csv" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_split_rejects_different_volume_group_rules(tmp_path: Path) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0
    plan = fx.split_plan(dataset_id=DS, plan_version=SPLIT, sampling_plan_version=SAMPLING, volume_group_rule={"kind": "bounds", "tie_rule": "boundary_value_to_lower_group"})
    write_document(folder(tmp_path) / "plans" / SPLIT / "split_plan.json", plan)
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 2
    assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- full volume rule in both plans (task 16.8)

TIE = "boundary_value_to_lower_group"


def bounds_rule(low: Any = 2, medium: Any = 4, *, kind: str = "bounds", tie: str = TIE) -> dict[str, Any]:
    return {"kind": kind, "low_max": low, "medium_max": medium, "tie_rule": tie}


def set_rules(root: Path, sampling_rule: dict[str, Any], split_rule: dict[str, Any]) -> None:
    """Rewrite the volume rule of both plans of the fixture root through the models and the canonical writer."""
    sampling_file = folder(root) / "plans" / SAMPLING / "sampling_plan.json"
    sampling = read_document(sampling_file, SamplingPlan).model_dump(mode="json")
    sampling["volume_group_rule"] = sampling_rule
    write_document(sampling_file, SamplingPlan.model_validate(sampling))
    split_file = folder(root) / "plans" / SPLIT / "split_plan.json"
    split = read_document(split_file, SplitPlan).model_dump(mode="json")
    split["volume_group_rule"] = split_rule
    write_document(split_file, SplitPlan.model_validate(split))


def test_split_with_matching_bounds_uses_the_split_plans_own_rule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build_root(tmp_path)
    set_rules(tmp_path, bounds_rule(), bounds_rule())
    assert run_workers(tmp_path) == 0
    seen: list[object] = []
    real = generation.split_workers

    def spy(counts: Any, rule: Any, seed: Any, odd_rule: Any) -> Any:
        seen.append(rule)
        return real(counts, rule, seed, odd_rule)

    monkeypatch.setattr(generation, "split_workers", spy)
    assert run_split(tmp_path) == 0
    assert [type(r).__name__ for r in seen] == ["SplitVolumeRule"]
    split = json.loads(version_paths(tmp_path, "hash_only")["split"].read_text(encoding="utf-8"))
    # counts 1,1,2,3,4,6 with bounds 2 and 4: low 3, medium 2, high 1 (terciles would give 2, 2, 2)
    assert split["group_sizes"] == {
        "low": {"development": 2, "evaluation": 1},
        "medium": {"development": 1, "evaluation": 1},
        "high": {"development": 0, "evaluation": 1},
    }
    assert split["volume_group_rule"] == {"kind": "bounds", "tie_rule": TIE, "low_max": 2, "medium_max": 4}


def test_tercile_split_file_keeps_its_two_field_rule_record(tmp_path: Path) -> None:
    build_root(tmp_path)
    assert run_workers(tmp_path) == 0 and run_split(tmp_path) == 0
    split = json.loads(version_paths(tmp_path, "hash_only")["split"].read_text(encoding="utf-8"))
    assert split["volume_group_rule"] == {"kind": "terciles", "tie_rule": TIE}
    assert split["group_sizes"] == {g: {"development": 1, "evaluation": 1} for g in ("low", "medium", "high")}


@pytest.mark.parametrize(
    ("field", "sampling_rule", "split_rule"),
    [
        ("kind", bounds_rule(kind="terciles"), bounds_rule(kind="bounds")),
        ("tie_rule", bounds_rule(), bounds_rule(tie="other_tie_rule")),
        ("low_max", bounds_rule(2, 4), bounds_rule(3, 4)),
        ("medium_max", bounds_rule(2, 4), bounds_rule(2, 5)),
        ("low_max", bounds_rule(2, 4), {"kind": "bounds", "tie_rule": TIE, "medium_max": 4}),
        ("medium_max", bounds_rule(2, 4), {"kind": "bounds", "tie_rule": TIE, "low_max": 2}),
    ],
)
def test_split_refuses_a_rule_mismatch_in_any_one_field_and_names_it(
    tmp_path: Path, field: str, sampling_rule: dict[str, Any], split_rule: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    build_root(tmp_path)
    set_rules(tmp_path, bounds_rule(), bounds_rule())
    assert run_workers(tmp_path) == 0
    set_rules(tmp_path, sampling_rule, split_rule)
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 2
    err = capsys.readouterr().err
    assert "different Volume_Group rules" in err and f"{field} is" in err
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "rule",
    [
        bounds_rule(2, None),
        bounds_rule(None, 4),
        bounds_rule(None, None),
        bounds_rule(5, 2),
        bounds_rule(2, 4, tie="other_tie_rule"),
        bounds_rule(2, 4, kind="quartiles"),
    ],
)
def test_split_refuses_partial_or_invalid_rules_even_when_both_plans_match(
    tmp_path: Path, rule: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    build_root(tmp_path)
    set_rules(tmp_path, bounds_rule(), bounds_rule())
    assert run_workers(tmp_path) == 0
    set_rules(tmp_path, rule, rule)
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert run_split(tmp_path) == 2
    assert "Volume_Group rule cannot be applied" in capsys.readouterr().err
    assert snapshot(tmp_path) == before


def test_worker_sampler_refuses_the_same_invalid_rules(tmp_path: Path) -> None:
    build_root(tmp_path)
    for rule in (bounds_rule(2, None), bounds_rule(None, 4), bounds_rule(5, 2)):
        set_rules(tmp_path, rule, rule)
        before = snapshot(tmp_path)
        assert run_workers(tmp_path) == 2
        assert snapshot(tmp_path) == before


# ---------------------------------------------------------------- identical outputs (R14.2, mechanism B)


@pytest.mark.parametrize("route", ROUTES)
def test_two_output_roots_are_byte_identical(tmp_path: Path, route: str) -> None:
    roots = [tmp_path / "first", tmp_path / "second"]
    for root in roots:
        build_root(root, route=route)
        assert run_sample(root) == 0 and run_workers(root) == 0 and run_split(root) == 0
    first, second = (snapshot(r) for r in roots)
    assert first == second
    paths = version_paths(roots[0], route)
    assert all(p.exists() for p in paths.values())
    assert [k for k in first if k.startswith("data/samples/") or k.startswith("data/processed/") or k.startswith("data/cohorts/")]


def test_repeated_runs_in_one_root_give_the_same_data_bytes(tmp_path: Path) -> None:
    """A second run needs a fresh root (a normal run never overwrites); the data bytes match the first."""
    outputs = []
    for name in ("one", "two"):
        root = tmp_path / name
        build_root(root)
        assert run_sample(root) == 0 and run_workers(root) == 0 and run_split(root) == 0
        paths = version_paths(root, "hash_only")
        outputs.append({k: paths[k].read_bytes() for k in ("task_sample", "worker_sample", "worker_counts", "split")})
    assert outputs[0] == outputs[1]
