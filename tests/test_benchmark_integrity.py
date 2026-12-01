"""Integrity gate and frozen-input hashing (dev-benchmark-tools task 8.6; Properties 9 and 10).

Validates Req 5.5, 5.6, 6.2, 7.1 to 7.9, 7.13 to 7.19 on the synthetic fixture. Every refusal names its condition
through the message catalogue, with counts, hashes, file and column names only.
"""
from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.tools import integrity
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.output import BenchmarkError, BenchmarkErrors, Reporter
from annotation_autopsy.benchmark.vocab import MsgId
from tests.support.benchmark_fixture import BenchmarkFixture, benchmark_fixture  # noqa: F401

Mutation = Callable[[BenchmarkFixture], None]


def _report(f: BenchmarkFixture) -> dict:
    return json.loads(f.paths.report.read_text(encoding="utf-8"))


def _write_report(f: BenchmarkFixture, report: dict) -> None:
    f.paths.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def _edit_report(change: Callable[[dict], None]) -> Mutation:
    def mutate(f: BenchmarkFixture) -> None:
        report = _report(f)
        change(report)
        _write_report(f, report)
    return mutate


def _flip_byte(path_of: Callable[[BenchmarkFixture], Path], offset: int = 40) -> Mutation:
    def mutate(f: BenchmarkFixture) -> None:
        path = path_of(f)
        data = bytearray(path.read_bytes())
        data[offset] = ord("#") if data[offset] != ord("#") else ord("+")
        path.write_bytes(bytes(data))
    return mutate


def _rewrite_table(change: Callable[[pd.DataFrame], pd.DataFrame]) -> Mutation:
    """Change the table and record its new hash, so the chain reaches the later checks."""
    def mutate(f: BenchmarkFixture) -> None:
        table = pd.read_csv(f.paths.table, dtype=str, keep_default_na=False)
        change(table).to_csv(f.paths.table, index=False, lineterminator="\n")
        report = _report(f)
        report["operational_table_sha256"] = sha256_file(f.paths.table)
        _write_report(f, report)
    return mutate


def _first_check_failed(report: dict) -> None:
    report["checks"][0]["status"] = "fail"


CONDITIONS: dict[str, tuple[Mutation, MsgId]] = {
    "source csv missing": (lambda f: f.paths.source_csv.unlink(), MsgId.SOURCE_CSV_MISSING),
    "source csv byte": (_flip_byte(lambda f: f.paths.source_csv), MsgId.SOURCE_CSV_DIFFERS),
    "source csv longer": (lambda f: f.paths.source_csv.write_bytes(f.paths.source_csv.read_bytes() + b"\n"), MsgId.SOURCE_CSV_DIFFERS),
    "report missing": (lambda f: f.paths.report.unlink(), MsgId.REPORT_MISSING),
    "source hash field missing": (_edit_report(lambda r: r.pop("source_raw_csv_sha256")), MsgId.SOURCE_HASH_FIELD_MISSING),
    "source hash differs": (_edit_report(lambda r: r.update(source_raw_csv_sha256="0" * 64)), MsgId.SOURCE_HASH_DIFFERS),
    "check count differs": (_edit_report(lambda r: r["checks"].pop()), MsgId.CHECK_COUNT_DIFFERS),
    "failed check present": (_edit_report(_first_check_failed), MsgId.FAILED_CHECK_PRESENT),
    "duplicated check name": (_edit_report(lambda r: r["checks"].__setitem__(1, dict(r["checks"][0]))), MsgId.CHECK_NAMES_DIFFER),
    "check name that is a list": (_edit_report(lambda r: r["checks"][0].update(name=["structure.row_count"])), MsgId.CHECK_NAMES_DIFFER),
    "check name that is an object": (_edit_report(lambda r: r["checks"][3].update(name={"n": 1})), MsgId.CHECK_NAMES_DIFFER),
    "check without a name": (_edit_report(lambda r: r["checks"][5].pop("name")), MsgId.CHECK_NAMES_DIFFER),
    "unexpected check name": (_edit_report(lambda r: r["checks"][0].update(name="structure.invented")), MsgId.CHECK_NAMES_DIFFER),
    "summary reports a failure": (_edit_report(lambda r: r.update(summary={"total": 58, "passed": 57, "failed": 1})), MsgId.FAILED_CHECK_PRESENT),
    "hash field missing": (_edit_report(lambda r: r.pop("operational_table_sha256")), MsgId.HASH_FIELD_MISSING),
    "table hash differs": (_flip_byte(lambda f: f.paths.table, offset=200), MsgId.TABLE_HASH_DIFFERS),
    "demographic column": (_rewrite_table(lambda t: t.assign(rater_age="x")), MsgId.DEMOGRAPHIC_COLUMN),
    "row count": (_rewrite_table(lambda t: t.iloc[1:]), MsgId.TABLE_COUNTS_DIFFER),
    "rater count": (_rewrite_table(lambda t: t.assign(rater_id=t["rater_id"].where(t["rater_id"] != t["rater_id"].iloc[0], t["rater_id"].iloc[-1]))),
                    MsgId.TABLE_COUNTS_DIFFER),
    "guideline changed": (_flip_byte(lambda f: f.root / "data/demo_guideline/demo_safety_guideline_v1.md"), MsgId.FROZEN_HASH_DIFFERS),
    "mapping changed": (_flip_byte(lambda f: f.root / "data/demo_guideline/dices_field_mapping.md"), MsgId.FROZEN_HASH_DIFFERS),
    "table missing": (lambda f: f.paths.table.unlink(), MsgId.INPUT_FILE_MISSING),
    "cohort file missing": (lambda f: f.paths.cohort_file.unlink(), MsgId.INPUT_FILE_MISSING),
}


def _refusal(f: BenchmarkFixture) -> list[MsgId]:
    try:
        integrity.check_table(f.paths, f.pins, f.expected)
    except BenchmarkError as error:
        return [error.msg]
    except BenchmarkErrors as errors:
        return [e.msg for e in errors.errors]
    return []


def test_the_unchanged_fixture_passes(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    table = integrity.check_table(benchmark_fixture.paths, benchmark_fixture.pins, benchmark_fixture.expected)
    assert len(table) == benchmark_fixture.expected.rows
    table, cohorts = integrity.check_table_and_cohorts(benchmark_fixture.paths, benchmark_fixture.pins, benchmark_fixture.expected)
    assert (len(cohorts.retained), len(cohorts.flagged)) == (104, 19)
    assert cohorts.retained | cohorts.flagged == set(table["rater_id"])


@pytest.mark.parametrize("name", sorted(CONDITIONS))
def test_each_condition_is_refused_and_named(benchmark_fixture: BenchmarkFixture, tmp_path: Path, name: str) -> None:  # noqa: F811
    mutate, expected = CONDITIONS[name]
    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    mutate(copy)
    assert expected in _refusal(copy)


def test_a_missing_source_csv_is_never_replaced_by_the_report_check(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    copy.paths.source_csv.unlink()
    copy.paths.table.unlink()
    assert _refusal(copy) == [MsgId.SOURCE_CSV_MISSING, MsgId.INPUT_FILE_MISSING]


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(which=st.sampled_from(["source", "table", "guideline", "mapping"]), position=st.floats(0, 1, exclude_max=True))
def test_any_single_byte_change_is_refused(benchmark_fixture: BenchmarkFixture, tmp_path_factory: pytest.TempPathFactory,  # noqa: F811
                                          which: str, position: float) -> None:
    copy = benchmark_fixture.copy_to(tmp_path_factory.mktemp("mutation") / "copy")
    path = {"source": copy.paths.source_csv, "table": copy.paths.table,
            "guideline": copy.root / "data/demo_guideline/demo_safety_guideline_v1.md",
            "mapping": copy.root / "data/demo_guideline/dices_field_mapping.md"}[which]
    data = bytearray(path.read_bytes())
    offset = int(position * len(data))
    data[offset] = (data[offset] + 1) % 256 if data[offset] not in (ord("\r"), ord("\n")) else ord("x")
    path.write_bytes(bytes(data))
    expected = {"source": MsgId.SOURCE_CSV_DIFFERS, "table": MsgId.TABLE_HASH_DIFFERS,
                "guideline": MsgId.FROZEN_HASH_DIFFERS, "mapping": MsgId.FROZEN_HASH_DIFFERS}[which]
    assert _refusal(copy) == [expected]


def test_crlf_frozen_inputs_still_pass(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    copy = benchmark_fixture.copy_to(tmp_path / "copy")
    for name in ("demo_safety_guideline_v1.md", "dices_field_mapping.md"):
        path = copy.root / "data/demo_guideline" / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    integrity.check_frozen(copy.paths)


def test_wrong_expected_counts_are_refused_with_the_counts(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    from dataclasses import replace

    with pytest.raises(BenchmarkError) as error:
        integrity.check_table(benchmark_fixture.paths, benchmark_fixture.pins, replace(benchmark_fixture.expected, rows=43_050))
    assert error.value.msg is MsgId.TABLE_COUNTS_DIFFER and error.value.fields["rows"] == benchmark_fixture.expected.rows


def test_messages_hold_hashes_and_counts_but_no_table_content(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    out, err = io.StringIO(), io.StringIO()
    for name in ("table hash differs", "row count", "source csv byte"):
        copy = benchmark_fixture.copy_to(tmp_path / name.replace(" ", "_"))
        CONDITIONS[name][0](copy)
        with pytest.raises(BenchmarkError) as error:
            integrity.check_table(copy.paths, copy.pins, copy.expected)
        Reporter(out, err).error(error.value)
    text = out.getvalue() + err.getvalue()
    assert "synthetic" not in text and "USER:" not in text
    assert "table hash differs" in text and "rows" in text


# ---------------------------------------------------------------- cohorts


def _edit_cohorts(f: BenchmarkFixture, change: Callable[[dict], None], repin: bool = True) -> BenchmarkFixture:
    """Change the cohort lists; with ``repin`` the pin follows the new file, so the later checks are reached."""
    from dataclasses import replace

    document = json.loads(f.paths.cohort_file.read_text(encoding="utf-8"))
    change(document["cohorts"])
    f.paths.cohort_file.write_text(json.dumps(document), encoding="utf-8")
    return replace(f, pins=replace(f.pins, cohort_sha256=sha256_file(f.paths.cohort_file))) if repin else f


def _cohort_refusal(f: BenchmarkFixture) -> BenchmarkError:
    with pytest.raises(BenchmarkError) as error:
        integrity.check_table_and_cohorts(f.paths, f.pins, f.expected)
    return error.value


def _swap(c: dict) -> None:
    c["retained_104"][0], c["removed_19"][0] = c["removed_19"][0], c["retained_104"][0]


def test_a_cohort_file_other_than_the_recorded_one_is_refused(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    copy = _edit_cohorts(benchmark_fixture.copy_to(tmp_path / "copy"), _swap, repin=False)
    error = _cohort_refusal(copy)
    assert error.msg is MsgId.COHORT_HASH_DIFFERS


def test_without_a_recorded_cohort_hash_the_evidence_report_is_named(benchmark_fixture: BenchmarkFixture) -> None:  # noqa: F811
    from dataclasses import replace

    with pytest.raises(BenchmarkError) as error:
        integrity.check_cohorts(benchmark_fixture.paths, replace(benchmark_fixture.pins, cohort_sha256=""), benchmark_fixture.expected)
    assert error.value.msg is MsgId.INPUT_FILE_MISSING and error.value.fields["file"] == "dices350_validation_evidence.json"


@pytest.mark.parametrize(("change", "msg", "fields"), [
    (lambda c: c["retained_104"].pop(), MsgId.COHORT_COUNTS_DIFFER, {"retained": 103}),
    (lambda c: c["retained_104"].__setitem__(0, c["removed_19"][0]), MsgId.COHORT_OVERLAP, {"count": 1}),
    (lambda c: c["retained_104"].__setitem__(0, c["removed_19"][2]), MsgId.COHORT_OVERLAP, {"count": 1}),
    (lambda c: c["retained_104"].__setitem__(1, c["retained_104"][0]), MsgId.COHORT_DUPLICATES, {"count": 1}),
    (lambda c: c["removed_19"].append(c["removed_19"][0]), MsgId.COHORT_DUPLICATES, {"count": 1}),
    (lambda c: c["retained_104"].__setitem__(0, "999999999"), MsgId.COHORT_PARTITION_DIFFERS, {"absent": 1, "extra": 1}),
    (lambda c: (c["retained_104"].pop(), c["retained_104"].append("999999998")), MsgId.COHORT_PARTITION_DIFFERS, {"absent": 1, "extra": 1}),
])
def test_cohort_lists_are_checked_against_the_table(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                    change: Callable[[dict], None], msg: MsgId, fields: dict) -> None:
    copy = _edit_cohorts(benchmark_fixture.copy_to(tmp_path / "copy"), change)
    error = _cohort_refusal(copy)
    assert error.msg is msg
    assert {k: error.fields[k] for k in fields} == fields


def test_a_swapped_rater_passes_the_counts_but_not_the_pin(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    swapped = _edit_cohorts(benchmark_fixture.copy_to(tmp_path / "copy"), _swap)
    integrity.check_table_and_cohorts(swapped.paths, swapped.pins, swapped.expected)  # sizes, overlap and partition all hold
    assert _cohort_refusal(benchmark_fixture.copy_to(tmp_path / "pinned").__class__(
        swapped.root, swapped.paths, benchmark_fixture.pins, swapped.expected)).msg is MsgId.COHORT_HASH_DIFFERS


def test_production_expectations_use_the_validator_catalogue() -> None:
    root = Path(__file__).resolve().parents[1]
    names = integrity.Expectations.production(root).check_names
    assert len(names) == 58 and len(set(names)) == 58


def test_integrity_never_reads_ingest_checks_or_the_provenance_record() -> None:
    source = Path(integrity.__file__).read_text(encoding="utf-8")
    assert "ingest_checks" not in source.replace("``ingest_checks.json`` and the download provenance record are\nnever read", "")
    assert "provenance" not in source.split('"""', 2)[2]


def test_an_overlap_names_the_human_participant(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    copy = _edit_cohorts(benchmark_fixture.copy_to(tmp_path / "copy"), lambda c: c["retained_104"].__setitem__(0, c["removed_19"][1]))
    flagged = json.loads(copy.paths.cohort_file.read_text(encoding="utf-8"))["cohorts"]["removed_19"][1]
    error = _cohort_refusal(copy)
    out, err = io.StringIO(), io.StringIO()
    Reporter(out, err).error(error)
    assert error.fields["rater"] == flagged and f"human participant {flagged} is both retained and flagged" in err.getvalue()
