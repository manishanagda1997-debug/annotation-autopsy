"""Conversation reserves (dev-benchmark-tools tasks 30.1 to 30.3; Req 29)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commands import find_candidates, make_reserves
from annotation_autopsy.benchmark.plan.families import FamilyFile, family_file_bytes
from annotation_autopsy.benchmark.plan.reserves import (
    FILE_NAME,
    ReserveFile,
    build_reserves,
    load_reserves,
    outside,
    reserve_bytes,
    split_ids,
    structure_problems,
    table_problems,
)
from annotation_autopsy.benchmark.review.seal import pool_failures
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.vocab import Split
from tests.support.benchmark_families import fam
from tests.support.benchmark_fixture import BenchmarkFixture, benchmark_fixture  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
COMMITTED = ROOT / "benchmark" / FILE_NAME
TABLE = "a" * 64
POPULATION_350 = [str(c) for c in range(1001, 1351)]

IDS = st.lists(st.integers(0, 10**6).map(str), min_size=2, max_size=60, unique=True)


def _reserves(ids: list[str], seed: int = 7, dev: int | None = None) -> ReserveFile:
    return build_reserves(ids, seed, dev if dev is not None else len(ids) // 3 or 1, TABLE)


def _tampered(reserves: ReserveFile, **changes: object) -> ReserveFile:
    return ReserveFile.model_validate({**reserves.model_dump(mode="json"), **changes})


# ---------------------------------------------------------------- the split itself

def test_350_conversations_give_117_dev_and_233_heldout() -> None:
    reserves = _reserves(POPULATION_350, seed=20261202, dev=117)
    assert (reserves.dev_count, reserves.heldout_count) == (117, 233)
    assert sorted((*reserves.dev, *reserves.heldout), key=int) == POPULATION_350
    assert not set(reserves.dev) & set(reserves.heldout) and structure_problems(reserves) == []


@settings(max_examples=60, deadline=None)
@given(ids=IDS, seed=st.integers(0, 10**9), data=st.data())
def test_every_id_lands_in_exactly_one_reserve_and_the_split_repeats(ids: list[str], seed: int, data: st.DataObject) -> None:
    dev_count = data.draw(st.integers(1, len(ids) - 1))
    first = build_reserves(ids, seed, dev_count, TABLE)
    shuffled = data.draw(st.permutations(ids))
    assert reserve_bytes(build_reserves(list(shuffled), seed, dev_count, TABLE)) == reserve_bytes(first)
    assert len(first.dev) == dev_count and len(first.heldout) == len(ids) - dev_count
    assert sorted((*first.dev, *first.heldout), key=int) == sorted(ids, key=int)
    assert structure_problems(first) == []


def test_the_split_refuses_duplicates_and_an_empty_reserve() -> None:
    with pytest.raises(ValueError):
        split_ids(["1", "1", "2"], 1, 1)
    for dev_count in (0, 3):
        with pytest.raises(ValueError):
            split_ids(["1", "2", "3"], 1, dev_count)


# ---------------------------------------------------------------- the file checks

@pytest.mark.parametrize("changes, check", [
    ({"dev": ["1", "2", "2"]}, "reserve_duplicate_id"),
    ({"heldout": ["1"]}, "reserve_overlap"),
    ({"dev_count": 2}, "reserve_count_mismatch"),
    ({"seed": 8}, "reserve_not_reproduced"),
])
def test_a_tampered_file_names_the_failed_check(changes: dict[str, object], check: str) -> None:
    reserves = _reserves([str(c) for c in range(1, 13)], dev=4)
    if "dev" in changes:
        changes = {"dev": [*reserves.dev[:-1], reserves.dev[0]]}
    if "heldout" in changes:
        changes = {"heldout": [reserves.dev[0], *reserves.heldout[1:]]}
    assert check in structure_problems(_tampered(reserves, **changes))


def test_a_missing_or_unexpected_id_is_a_source_mismatch() -> None:
    reserves = _reserves([str(c) for c in range(1, 13)], dev=4)
    assert "reserve_source_mismatch" in structure_problems(_tampered(reserves, heldout=list(reserves.heldout[1:]), heldout_count=7))
    assert "reserve_source_mismatch" in structure_problems(_tampered(reserves, heldout=[*reserves.heldout, "99"], heldout_count=9))
    assert structure_problems(_tampered(reserves, dev=["x", *reserves.dev[1:]])) == ["reserve_id_invalid"]


def test_a_changed_table_or_population_is_detected() -> None:
    ids = [str(c) for c in range(1, 13)]
    reserves = _reserves(ids, dev=4)
    assert table_problems(reserves, ids, TABLE) == []
    assert table_problems(reserves, ids, "b" * 64) == ["reserve_table_changed"]
    assert table_problems(reserves, [*ids, "13"], TABLE) == ["reserve_population_changed"]
    assert table_problems(reserves, ids[1:], TABLE) == ["reserve_population_changed"]


def test_outside_counts_ids_of_the_other_reserve() -> None:
    reserves = _reserves([str(c) for c in range(1, 13)], dev=4)
    assert outside(reserves, Split.DEV, reserves.dev) == 0
    assert outside(reserves, Split.DEV, [*reserves.dev, reserves.heldout[0]]) == 1
    assert outside(reserves, Split.HELDOUT, reserves.dev) == len(reserves.dev)


def test_an_unreadable_or_unknown_file_is_refused(tmp_path: Path) -> None:
    from annotation_autopsy.benchmark.tools.output import BenchmarkError
    for text in ("{", json.dumps({"kind": "conversation_reserves"})):
        path = tmp_path / FILE_NAME
        path.write_text(text, encoding="utf-8")
        with pytest.raises(BenchmarkError):
            load_reserves(path)
    with pytest.raises(BenchmarkError):
        load_reserves(tmp_path / "absent.json")


def test_the_sealer_needs_a_pool_report_with_the_reserve() -> None:
    families = FamilyFile(schema_version=1, kind="family_file", split="dev", families=(fam("fa", "dev", "supported", ("2.1",), planned=1),))
    report = {"kind": "pool_report", "status": "pass", "assignable": True, "family_file_sha256": "f", "candidates_sha256": "c",
              "families": [{"family_id": "fa", "candidates": 3, "planned": 1}], "reserve": "dev", "reserves_sha256": "d" * 64}
    assert pool_failures(report, "f", "c", families, "d" * 64) == []
    assert pool_failures({**report, "reserve": "heldout"}, "f", "c", families, "d" * 64) == ["pool_report_no_reserve"]
    assert pool_failures({k: v for k, v in report.items() if k != "reserves_sha256"}, "f", "c", families, "d" * 64) == [
        "pool_report_no_reserve", "pool_report_stale"]
    assert pool_failures(report, "f", "c", families, "e" * 64) == ["pool_report_stale"]


def test_sealing_fails_when_the_reserve_file_changes_after_the_pool_report(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                          capsys: pytest.CaptureFixture[str]) -> None:
    from datetime import datetime, timezone

    from annotation_autopsy.benchmark.commands import seal_split
    from tests.support.benchmark_build import sealable_round

    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    now = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    files, out = sealable_round(f, tmp_path, now)
    bench = tmp_path / "bench"
    bench.mkdir()
    argv = ["--split", "dev", "--round", "1", "--work-folder", str(out), "--family-file", str(files["family"]), "--candidates-file",
            str(files["candidates"]), "--reserves-file", str(f.reserves_file), "--authoring-file", str(files["authoring"]),
            "--selection-file", str(files["selection"]), "--used-ids-file", str(files["used"]), "--seed", "9", "--output-folder", str(bench)]
    reserves = load_reserves(f.reserves_file)
    rebuilt = build_reserves(sorted((*reserves.dev, *reserves.heldout), key=int), reserves.seed + 1, reserves.dev_count,
                             reserves.source.operational_table_sha256)
    f.reserves_file.write_bytes(reserve_bytes(rebuilt))
    capsys.readouterr()
    assert run(lambda a: seal_split.main(a, root=f.root, pins=f.pins, expected=f.expected, now=lambda: now), argv) == 1
    assert "pool_report_stale" in capsys.readouterr().err
    assert not (bench / "split_hashes.md").exists()


# ---------------------------------------------------------------- the commands

def test_make_reserves_writes_the_split_and_prints_counts_only(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    f = benchmark_fixture

    def command(argv):  # noqa: ANN001, ANN202
        return make_reserves.main(argv, root=f.root, pins=f.pins, expected=f.expected)

    out = tmp_path / "out"
    argv = ["--seed", "3", "--dev-count", "13", "--output-folder", str(out), "--create-output-folder"]
    assert run(command, argv) == 0
    printed = capsys.readouterr()
    reserves = load_reserves(out / FILE_NAME)
    assert (reserves.dev_count, reserves.heldout_count, reserves.seed) == (13, f.expected.conversations - 13, 3)
    assert reserves.source.operational_table_sha256 == sha256_file(f.paths.table) and structure_problems(reserves) == []
    assert f"{FILE_NAME}: 13 dev and {f.expected.conversations - 13} held-out conversations" in printed.out
    assert printed.err == "" and len(printed.out.splitlines()) == 2  # the counts and the pass line, never an id
    first = (out / FILE_NAME).read_bytes()
    assert run(command, [*argv, "--overwrite"]) == 0 and (out / FILE_NAME).read_bytes() == first
    for bad in ("0", str(f.expected.conversations)):
        assert run(command, ["--seed", "3", "--dev-count", bad, "--output-folder", str(tmp_path / "bad"), "--create-output-folder"]) == 2
    assert not (tmp_path / "bad").exists()
    assert run(command, ["--seed", "3", "--output-folder", str(out)]) == 2


def _finder(f: BenchmarkFixture):  # noqa: ANN202
    return lambda argv: find_candidates.main(argv, root=f.root, pins=f.pins, expected=f.expected)


def _plain(split: str) -> FamilyFile:
    return FamilyFile(schema_version=1, kind="family_file", split=split, families=(
        fam("plain_miss", split, "supported", ("2.1",), field="q2_advice", direction="missed_issue"),))


@pytest.mark.parametrize("split", ["dev", "heldout"])
def test_candidates_come_only_from_the_reserve_of_the_split(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                            split: str) -> None:
    f = benchmark_fixture
    reserves_file = tmp_path / FILE_NAME
    reserves_file.write_bytes(make_split(f, dev_count=f.expected.conversations // 2))
    family_file = tmp_path / f"families_{split}.json"
    family_file.write_bytes(family_file_bytes(_plain(split)))
    out = tmp_path / "out"
    assert run(_finder(f), ["--family-file", str(family_file), "--seed", "5", "--reserves-file", str(reserves_file), "--reserve", split,
                            "--output-folder", str(out), "--create-output-folder"]) == 0
    content = json.loads((out / "candidates.json").read_text(encoding="utf-8"))
    found = [c["conversation_id"] for e in content["families"] for c in e["candidates"]]
    reserves = load_reserves(reserves_file)
    assert found and outside(reserves, Split(split), found) == 0
    assert content["reserve"] == split and content["reserves_sha256"] == sha256_file(reserves_file)


def make_split(f: BenchmarkFixture, dev_count: int) -> bytes:
    import pandas as pd

    from annotation_autopsy.benchmark.plan.reserves import source_ids
    table = pd.read_csv(f.paths.table, dtype=str, keep_default_na=False)
    return reserve_bytes(build_reserves(source_ids(table["conversation_id"]), 4, dev_count, sha256_file(f.paths.table)))


@pytest.mark.parametrize("case", ["no_reserve", "no_file", "other_split", "absent_file", "invalid_file", "other_table"])
def test_the_finder_never_falls_back_to_the_whole_table(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                       case: str) -> None:
    f = benchmark_fixture
    reserves_file = tmp_path / FILE_NAME
    reserves_file.write_bytes(make_split(f, dev_count=f.expected.conversations // 2))
    if case == "invalid_file":
        reserves_file.write_text("{}", encoding="utf-8")
    if case == "other_table":
        reserves = load_reserves(reserves_file)
        changed = {**reserves.model_dump(mode="json"), "source": {**reserves.source.model_dump(), "operational_table_sha256": "b" * 64}}
        reserves_file.write_bytes(reserve_bytes(ReserveFile.model_validate(changed)))
    family_file = tmp_path / "families_dev.json"
    family_file.write_bytes(family_file_bytes(_plain("dev")))
    argv = ["--family-file", str(family_file), "--seed", "5", "--reserves-file", str(reserves_file if case != "absent_file" else tmp_path / "x.json"),
            "--reserve", "heldout" if case == "other_split" else "dev", "--output-folder", str(tmp_path / "out"), "--create-output-folder"]
    if case == "no_reserve":
        argv = argv[:6] + argv[8:]
    if case == "no_file":
        argv = argv[:4] + argv[6:]
    assert run(_finder(f), argv) == 2
    assert not (tmp_path / "out" / "candidates.json").exists()


# ---------------------------------------------------------------- the committed split

def test_the_committed_split_holds_117_dev_and_233_heldout_conversations() -> None:
    reserves = load_reserves(COMMITTED)
    assert (reserves.dev_count, reserves.heldout_count, reserves.source.conversation_count) == (117, 233, 350)
    assert reserves.algorithm == "sha256-seed-id-v1" and reserves.seed == 20261202
    assert structure_problems(reserves) == []
    assert COMMITTED.read_bytes() == reserve_bytes(reserves)


@pytest.mark.parametrize("change", ["table_hash", "population"])
def test_sealing_fails_when_the_reserve_file_no_longer_matches_the_table(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                        capsys: pytest.CaptureFixture[str], change: str) -> None:
    """An internally consistent Reserve_File built for another table, with the pool report refreshed to its hash."""
    from datetime import datetime, timezone

    from annotation_autopsy.benchmark.commands import check_pool, seal_split
    from tests.support.benchmark_build import sealable_round

    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    now = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
    files, out = sealable_round(f, tmp_path, now)
    reserves = load_reserves(f.reserves_file)
    ids = sorted((*reserves.dev, *reserves.heldout), key=int)
    if change == "table_hash":
        other = build_reserves(ids, reserves.seed, reserves.dev_count, "b" * 64)
    else:
        extra = next(str(c) for c in range(900000, 901000)  # an added id that leaves the dev reserve unchanged
                     if build_reserves([*ids, str(c)], reserves.seed, reserves.dev_count, TABLE).dev == reserves.dev)
        other = build_reserves([*ids, extra], reserves.seed, reserves.dev_count, reserves.source.operational_table_sha256)
    assert structure_problems(other) == []
    f.reserves_file.write_bytes(reserve_bytes(other))
    candidates = json.loads(files["candidates"].read_text(encoding="utf-8"))
    candidates["reserves_sha256"] = sha256_file(f.reserves_file)
    files["candidates"].write_text(json.dumps(candidates), encoding="utf-8")
    assert run(lambda a: check_pool.main(a, now=lambda: now),
               ["--family-file", str(files["family"]), "--candidates-file", str(files["candidates"]), "--reserves-file", str(f.reserves_file),
                "--output-folder", str(out), "--overwrite"]) == 0
    bench = tmp_path / "bench"
    bench.mkdir()
    argv = ["--split", "dev", "--round", "1", "--work-folder", str(out), "--family-file", str(files["family"]), "--candidates-file",
            str(files["candidates"]), "--reserves-file", str(f.reserves_file), "--authoring-file", str(files["authoring"]),
            "--selection-file", str(files["selection"]), "--used-ids-file", str(files["used"]), "--seed", "9", "--output-folder", str(bench)]
    capsys.readouterr()
    assert run(lambda a: seal_split.main(a, root=f.root, pins=f.pins, expected=f.expected, now=lambda: now), argv) == 1
    printed = capsys.readouterr().err
    assert "seal check failed: reserve_file_invalid" in printed and "pool_report_stale" not in printed
    assert not (bench / "split_hashes.md").exists()
