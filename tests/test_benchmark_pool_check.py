"""Property 13: the pool check flags thin families (dev-benchmark-tools tasks 12.3, 12.4; Req 9)."""
from __future__ import annotations

import itertools
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commands.check_pool import main
from annotation_autopsy.benchmark.plan.families import FamilyFile, family_file_bytes
from annotation_autopsy.benchmark.plan.pool_check import assignable, pool_check
from annotation_autopsy.benchmark.plan.reserves import ReserveFile, build_reserves, reserve_bytes
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_families import fam

FAMILIES = st.dictionaries(st.sampled_from(["fa", "fb", "fc"]), st.integers(1, 2), min_size=1, max_size=3)
CONVERSATIONS = [str(c) for c in range(1, 8)]


def _brute_force(lists: dict[str, list[str]], planned: dict[str, int]) -> bool:
    slots = [f for f in sorted(planned) for _ in range(planned[f])]
    options = [lists.get(f, []) for f in slots]
    return any(len(set(choice)) == len(choice) for choice in itertools.product(*options)) if slots else True


def _file(lists: dict[str, list[str]]) -> dict:
    return {"kind": "candidate_file", "families": [{"family_id": f, "candidates": [{"conversation_id": c} for c in cs]} for f, cs in lists.items()]}


@given(planned=FAMILIES, data=st.data())
def test_flags_and_assignment_match_a_brute_force_model(planned: dict[str, int], data: st.DataObject) -> None:
    lists = {f: data.draw(st.lists(st.sampled_from(CONVERSATIONS), unique=True, max_size=7)) for f in planned}
    result = pool_check(_file(lists), planned)
    assert {r.family_id: r.flagged for r in result.rows} == {f: len(lists[f]) < 3 * planned[f] for f in planned}
    assert result.assignable == _brute_force(lists, planned)
    counts = {c: sum(c in lists[f] for f in planned) for c in CONVERSATIONS}
    assert result.shared == sum(1 for n in counts.values() if n > 1)
    assert result.passed == (result.assignable and not any(r.flagged for r in result.rows))


def test_a_shared_pool_can_be_counted_yet_not_assignable() -> None:
    lists = {"fa": ["1", "2", "3"], "fb": ["1", "2", "3"]}
    result = pool_check(_file(lists), {"fa": 1, "fb": 1})
    assert not any(r.flagged for r in result.rows) and result.shared == 3 and result.assignable
    assert not assignable({"fa": ["1"], "fb": ["1"]}, {"fa": 1, "fb": 1})


# ---------------------------------------------------------------- the command

FAMILY_FILE = FamilyFile(schema_version=1, kind="family_file", split="dev",
                         families=(fam("fa", "dev", "supported", ("2.1",), planned=1), fam("fb", "dev", "supported", ("2.3",), planned=1)))
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


POPULATION = [str(c) for c in range(1, 21)]


def _reserves(dev_ids: set[str]) -> ReserveFile:
    """A real split of ``POPULATION`` with one held-out id, using the first seed whose dev reserve holds ``dev_ids``."""
    for seed in range(1000):
        reserves = build_reserves(POPULATION, seed, len(POPULATION) - 1, "0" * 64)
        if dev_ids <= set(reserves.dev):
            return reserves
    raise AssertionError("no seed keeps the ids in the dev reserve")


def _inputs(tmp: Path, lists: dict[str, list[str]], dev_ids: set[str] | None = None,
            changes: dict[str, object] | None = None) -> list[str]:
    family = tmp / "families_dev.json"
    family.write_bytes(family_file_bytes(FAMILY_FILE))
    reserves_file = tmp / "conversation_reserves.json"
    reserves_file.write_bytes(reserve_bytes(_reserves(dev_ids if dev_ids is not None else {c for cs in lists.values() for c in cs})))
    content = {**_file(lists), "seed": 11, "split": "dev", "family_file_sha256": sha256_file(family), "reserve": "dev",
               "reserves_sha256": sha256_file(reserves_file), **(changes or {})}
    candidates = tmp / "candidates.json"
    candidates.write_bytes(canonical_json_bytes(content))
    return ["--family-file", str(family), "--candidates-file", str(candidates), "--reserves-file", str(reserves_file),
            "--output-folder", str(tmp / "out"), "--create-output-folder"]


def test_a_pass_writes_the_report_with_date_seed_and_hashes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3"], "fb": ["4", "5", "6", "7"]})
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 0
    report = json.loads((tmp_path / "out" / "pool_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "pass" and report["date"] == "2026-12-01" and report["seed"] == 11
    assert report["family_file_sha256"] == sha256_file(tmp_path / "families_dev.json")
    assert report["candidates_sha256"] == sha256_file(tmp_path / "candidates.json")
    assert report["reserve"] == "dev" and report["reserves_sha256"] == sha256_file(tmp_path / "conversation_reserves.json")
    assert "fa: 3 candidates for 1 planned cases" in capsys.readouterr().out


def test_a_thin_family_exits_1_and_writes_no_passing_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2"], "fb": ["4", "5", "6"]})
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 1
    assert "fa: redesign or drop (2 candidates, at least 3 needed)" in capsys.readouterr().err
    assert not (tmp_path / "out" / "pool_report.json").exists()


def test_candidates_of_another_family_file_are_refused(tmp_path: Path) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3"], "fb": ["4", "5", "6"]})
    (tmp_path / "families_dev.json").write_bytes(family_file_bytes(FAMILY_FILE) + b"\n")
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 2


def test_without_an_output_folder_nothing_is_written(tmp_path: Path) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3"], "fb": ["4", "5", "6"]})
    assert run(lambda a: main(a, now=lambda: NOW), argv[:4]) == 2
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- reserves (Req 29)

def test_a_candidate_outside_the_reserve_fails_even_when_the_pool_is_large(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    held = _reserves({str(c) for c in range(1, 8)}).heldout[0]
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3", held], "fb": ["4", "5", "6", "7"]}, dev_ids={str(c) for c in range(1, 8)})
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 1
    assert "fa: 1 candidates are outside the reserve of its split" in capsys.readouterr().err
    assert not (tmp_path / "out" / "pool_report.json").exists()


@pytest.mark.parametrize("changes, check", [({"reserve": "heldout"}, "reserve_not_family_split"),
                                            ({"split": "heldout"}, "reserve_not_family_split"),
                                            ({"reserves_sha256": "f" * 64}, "reserve_file_differs")])
def test_a_candidate_file_from_another_reserve_or_reserve_file_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                                         changes: dict[str, object], check: str) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3"], "fb": ["4", "5", "6"]}, changes=changes)
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 2
    assert f"conversation_reserves.json: {check}" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_the_pool_check_needs_a_reserve_file(tmp_path: Path) -> None:
    argv = _inputs(tmp_path, {"fa": ["1", "2", "3"], "fb": ["4", "5", "6"]})
    i = argv.index("--reserves-file")
    assert run(lambda a: main(a, now=lambda: NOW), argv[:i] + argv[i + 2:]) == 2
    (tmp_path / "conversation_reserves.json").unlink()
    assert run(lambda a: main(a, now=lambda: NOW), argv) == 2
