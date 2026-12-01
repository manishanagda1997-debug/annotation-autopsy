"""Smoke test of the synthetic benchmark fixture (dev-benchmark-tools task 8.1)."""
from __future__ import annotations

import json

import pandas as pd

from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401


def test_the_fixture_has_every_input_in_the_repository_layout(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    paths = benchmark_fixture.paths
    for path in (paths.source_csv, paths.table, paths.report, paths.cohort_file, paths.frozen_inputs):
        assert path.is_file(), path.name
    assert paths.source_csv.stat().st_size == benchmark_fixture.pins.size
    assert sha256_file(paths.source_csv) == benchmark_fixture.pins.sha256


def test_the_report_is_current_for_the_table(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    report = json.loads(benchmark_fixture.paths.report.read_text(encoding="utf-8"))
    assert report["operational_table_sha256"] == sha256_file(benchmark_fixture.paths.table)
    assert report["source_raw_csv_sha256"] == benchmark_fixture.pins.sha256
    assert report["summary"] == {"total": 58, "passed": 58, "failed": 0}


def test_the_table_and_cohorts_have_the_expected_counts(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    table = pd.read_csv(benchmark_fixture.paths.table, dtype=str, keep_default_na=False)
    expected = benchmark_fixture.expected
    assert (len(table), table["conversation_id"].nunique(), table["rater_id"].nunique()) == (expected.rows, expected.conversations, expected.raters)
    cohorts = json.loads(benchmark_fixture.paths.cohort_file.read_text(encoding="utf-8"))["cohorts"]
    assert (len(cohorts["retained_104"]), len(cohorts["removed_19"])) == (104, 19)


def test_demographic_markers_stay_out_of_the_operational_table(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    assert DEMOGRAPHIC_MARKER in benchmark_fixture.paths.source_csv.read_text(encoding="utf-8")
    table_text = benchmark_fixture.paths.table.read_text(encoding="utf-8")
    assert DEMOGRAPHIC_MARKER not in table_text
    assert not set(DEMOGRAPHIC_FIELDS) & set(table_text.splitlines()[0].split(","))
