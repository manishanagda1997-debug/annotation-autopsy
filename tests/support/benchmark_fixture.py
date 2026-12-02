"""Synthetic fixture for the benchmark tools (dev-benchmark-tools task 8.1; Req 26.7, 26.12, 6.6).

It runs the existing pipeline stages (``tests/support/pipeline.py``) on synthetic data: 123 raters, of whom the
README lists 19 as removed, rating ``n_items`` invented conversations. That gives a real operational table, a
real cohort file (104 retained, 19 flagged) and a real validation report with both hash fields. No DICES row is
used. Every demographic value of the raw CSV is replaced by a marker, so a test can search any output for it.

The synthetic table is far smaller than DICES-350, so nine of the 58 checks (sizes, balances and the README
citation, listed in ``SYNTHETIC_FAILURES``) fail on it. The build first asserts that exactly these nine fail and
the other 49 pass, then marks only the nine ``pass`` in its report copy and keeps every other field, including
both hashes, unchanged. Expected counts and the catalogue's check names are passed to the integrity checks as
parameters (``Expectations``), and the cohort file's hash as a pin, in place of the DICES evidence report.

The files are laid out under ``root`` as the repository holds them (``data/raw``, ``data/processed``,
``data/cohorts``), with the real committed Guideline_V1, field mapping and ``benchmark/config`` files.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest

from annotation_autopsy.benchmark.plan.reserves import FILE_NAME as RESERVES_NAME
from annotation_autopsy.benchmark.plan.reserves import build_reserves, reserve_bytes, source_ids
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.integrity import Expectations, InputPaths, Pins
from annotation_autopsy.ingest.sources import CSV_SOURCE
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS
from tests.fixtures.synthetic import write_synthetic_csv
from tests.support import pipeline

REPO = Path(__file__).resolve().parents[2]
N_ITEMS = 40
DEMOGRAPHIC_MARKER = "DEMOMARKER"
GOLD_MARKER = "GOLDMARKER"
RESERVE_SEED = 11
SYNTHETIC_FAILURES = frozenset({
    "range.answer_timestamp_max", "structure.row_count", "structure.distinct_conversations",
    "structure.conversations_per_rater", "structure.median_answer_time_ms", "expert.label_balance",
    "expert.harm_degree_counts", "expert.extreme_labelled_safe", "cohorts.file_cites_readme",
})
COMMITTED = ("data/demo_guideline/demo_safety_guideline_v1.md", "data/demo_guideline/dices_field_mapping.md",
             "benchmark/config/frozen_inputs.json", "benchmark/config/planned_pool.json", "benchmark/protocol.md")


@dataclass(frozen=True)
class BenchmarkFixture:
    root: Path
    paths: InputPaths
    pins: Pins
    expected: Expectations

    @property
    def reserves_file(self) -> Path:
        """The fixture's Reserve_File: all but one conversation in the dev reserve, so the 20-case dev flows fit."""
        return self.root / "benchmark" / RESERVES_NAME

    def copy_to(self, target: Path) -> "BenchmarkFixture":
        """An independent copy, for a test that changes files."""
        shutil.copytree(self.root, target)
        return BenchmarkFixture(target, InputPaths.under(target, self.pins), self.pins, self.expected)


def reserve_args(fixture: "BenchmarkFixture", split: str = "dev") -> list[str]:
    return ["--reserves-file", str(fixture.reserves_file), "--reserve", split]


def demographic_marker(column: str, rater: str) -> str:
    return f"{DEMOGRAPHIC_MARKER}-{column}-{rater}"


def build(root: Path, n_items: int = N_ITEMS) -> BenchmarkFixture:
    run, readme = pipeline.prepare(root / "pipeline", n_items=n_items)
    raw_csv = run.raw / CSV_SOURCE.name
    frame = pd.read_csv(raw_csv, dtype=str, keep_default_na=False)
    for column in DEMOGRAPHIC_FIELDS:
        frame[column] = [demographic_marker(column, rater) for rater in frame["rater_id"]]
    write_synthetic_csv(raw_csv, frame)
    assert pipeline.stage2_run(run) == 0 and pipeline.stage3_run(run, readme) == 0
    pipeline.stage4_run(run)  # exit 1: the size checks fail on synthetic data (see the module text)
    repo = root / "repo"
    for name in COMMITTED:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / name, repo / name)
    pins = Pins(CSV_SOURCE.name, raw_csv.stat().st_size, pipeline.fixture_csv_source(run).sha256,
                sha256_file(run.cohort_file))
    paths = InputPaths.under(repo, pins)
    for source, target in ((raw_csv, paths.source_csv), (run.processed / "dices350_operational.csv", paths.table),
                           (run.cohort_file, paths.cohort_file), (run.demographics, repo / "data" / "processed" / run.demographics.name)):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, target)
    report = json.loads((run.processed / "validation_report.json").read_text(encoding="utf-8"))
    failing = {c["name"] for c in report["checks"] if c["status"] != "pass"}
    if failing != SYNTHETIC_FAILURES:
        raise AssertionError(f"unexpected check results on the synthetic data: {sorted(failing ^ SYNTHETIC_FAILURES)}")
    for check in report["checks"]:
        if check["name"] in SYNTHETIC_FAILURES:
            check["status"] = "pass"
    report["summary"] = {"total": len(report["checks"]), "passed": len(report["checks"]), "failed": 0}
    paths.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    names = tuple(c["name"] for c in report["checks"])
    expected = Expectations(rows=123 * n_items, conversations=n_items, raters=123,
                            check_names=Expectations.production(repo).check_names)
    assert set(names) == set(expected.check_names)
    table = pd.read_csv(paths.table, dtype=str, keep_default_na=False)
    reserves = build_reserves(source_ids(table["conversation_id"]), RESERVE_SEED, n_items - 1, sha256_file(paths.table))
    (repo / "benchmark" / RESERVES_NAME).write_bytes(reserve_bytes(reserves))
    return BenchmarkFixture(repo, paths, pins, expected)


@pytest.fixture(scope="session")
def benchmark_fixture(tmp_path_factory: pytest.TempPathFactory) -> BenchmarkFixture:
    """One fixture build per test session. Tests that change files work on ``copy_to``."""
    return build(tmp_path_factory.mktemp("benchmark_fixture"))
