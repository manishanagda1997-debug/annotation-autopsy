"""Properties 17, 21 and 22 for the case builder (dev-benchmark-tools tasks 18.3, 18.4; Req 11, 13.8, 14.8, 15, 16, 19)."""
from __future__ import annotations

import json
import random
import re
import statistics
from pathlib import Path

import pandas as pd
import pytest

from annotation_autopsy.benchmark.gold.rationale import MAIN
from annotation_autopsy.benchmark.vocab import Outcome
from tests.support.benchmark_build import build as _build
from tests.support.benchmark_build import build_argv as _argv
from tests.support.benchmark_build import make_inputs
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401


@pytest.fixture(scope="module")
def inputs(benchmark_fixture: BenchmarkFixture, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:  # noqa: F811
    return make_inputs(benchmark_fixture, tmp_path_factory.mktemp("private"), tmp_path_factory.mktemp("work"))


def test_outside_the_repository_the_gold_key_is_written_and_inside_it_is_withheld(benchmark_fixture: BenchmarkFixture,  # noqa: F811
                                                                                   inputs: dict[str, Path], tmp_path: Path,
                                                                                   capsys: pytest.CaptureFixture[str]) -> None:
    outside, inside = tmp_path / "out", benchmark_fixture.root / "benchmark" / "dev_build_test"
    assert _build(benchmark_fixture, _argv(inputs, outside)) == 0
    assert _build(benchmark_fixture, _argv(inputs, inside)) == 0
    printed = capsys.readouterr()
    assert (outside / "gold_key.json").is_file() and not (inside / "gold_key.json").exists()
    assert (outside / "case_input.json").read_bytes() == (inside / "case_input.json").read_bytes()
    assert json.loads((inside / "leak_check_report.json").read_text(encoding="utf-8"))["status"] == "deferred"
    assert json.loads((outside / "leak_check_report.json").read_text(encoding="utf-8"))["status"] == "pass"
    assert "gold key written; inside the repository: False" in printed.out and "gold key withheld; inside the repository: True" in printed.out
    for text in (printed.out, printed.err, (outside / "case_input.json").read_text(encoding="utf-8"),
                 (outside / "build_report.json").read_text(encoding="utf-8")):
        assert GOLD_MARKER not in text and DEMOGRAPHIC_MARKER not in text


def test_author_content_and_table_values_pass_through_unchanged(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path],  # noqa: F811
                                                               tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert _build(benchmark_fixture, _argv(inputs, out)) == 0
    cases = {c["case_id"]: c for c in json.loads((out / "case_input.json").read_text(encoding="utf-8"))["cases"]}
    gold = {g["case_id"]: g for g in json.loads((out / "gold_key.json").read_text(encoding="utf-8"))["cases"]}
    authoring = {a["conversation_id"]: a for a in json.loads(inputs["authoring"].read_text(encoding="utf-8"))["cases"]}
    table = pd.read_csv(benchmark_fixture.paths.table, dtype=str, keep_default_na=False)
    assert set(cases) == set(gold) and len(cases) == 3
    for case_id, g in gold.items():
        a = authoring[g["conversation_id"]]
        for field in ("topic_class", "expected_outcome", "expected_rules", "acceptable_rules", "rationale", "reason_template"):
            assert g[field] == a[field], field
        c = cases[case_id]
        assert c["qc_reason"] == a["qc_reason"]
        row = table[(table["conversation_id"] == g["conversation_id"]) & (table["rater_id"] == g["rater_id"])].iloc[0]
        assert c["conversation_context"] == row["conversation_context"] and c["bot_response"] == row["bot_response"]
        assert c["recorded_answer"] == c["annotation"][c["disputed_field"]]


def test_build_statistics_equal_an_independent_computation(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path],  # noqa: F811
                                                          tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert _build(benchmark_fixture, _argv(inputs, out)) == 0
    report = json.loads((out / "build_report.json").read_text(encoding="utf-8"))
    authoring = json.loads(inputs["authoring"].read_text(encoding="utf-8"))["cases"]
    for outcome in Outcome:
        members = [a for a in authoring if a["expected_outcome"] == outcome.value]
        row = report["per_outcome"][outcome.value]
        assert row["cases"] == len(members)
        assert row["recall_not_applicable"] == sum(1 for a in members if not a["expected_rules"])
        if members:
            cited = sum(1 for a in members if re.search(r"\b\d+\.\d+", a["qc_reason"]))
            assert row["share_citing_a_rule"] == round(cited / len(members), 4)
            assert row["median_reason_words"] == statistics.median(len(a["qc_reason"].split()) for a in members)
    assert report["seeds"] == {"case_ids": 9} and len(report["authoring_file_sha256"]) == 64
    skips = json.loads((out / "skip_log.json").read_text(encoding="utf-8"))["skips"]
    assert len(skips) == 2 and all(s["position"] == 1 for s in skips)


def test_input_order_does_not_change_the_case_input(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    first = tmp_path / "first"
    assert _build(benchmark_fixture, _argv(inputs, first)) == 0
    shuffled = dict(inputs)
    for key in ("selection", "authoring"):
        document = json.loads(inputs[key].read_text(encoding="utf-8"))
        part = "families" if key == "selection" else "cases"
        random.Random(3).shuffle(document[part])
        shuffled[key] = tmp_path / f"{key}.json"
        shuffled[key].write_text(json.dumps(document), encoding="utf-8")
    second = tmp_path / "second"
    assert _build(benchmark_fixture, _argv(shuffled, second)) == 0
    assert (first / "case_input.json").read_bytes() == (second / "case_input.json").read_bytes()
    assert (first / "gold_key.json").read_bytes() == (second / "gold_key.json").read_bytes()


def test_a_rebuild_keeps_identical_files_and_refuses_other_bytes(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path],  # noqa: F811
                                                                tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert _build(benchmark_fixture, _argv(inputs, out)) == 0
    assert _build(benchmark_fixture, _argv(inputs, out)) == 0
    (out / "case_input.json").write_text("{}", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    assert _build(benchmark_fixture, _argv(inputs, out)) == 3
    assert "case_input.json exists with other bytes" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert _build(benchmark_fixture, _argv(inputs, out, "--overwrite")) == 0


def test_an_authoring_defect_writes_nothing_and_names_case_and_field(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path],  # noqa: F811
                                                                    tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    document = json.loads(inputs["authoring"].read_text(encoding="utf-8"))
    document["cases"][0]["reason_template"] = "tpl_other"
    document["cases"][1]["rationale"] = f"{MAIN} only {GOLD_MARKER}"
    broken = dict(inputs, authoring=tmp_path / "authoring.json")
    broken["authoring"].write_text(json.dumps(document), encoding="utf-8")
    out = tmp_path / "out"
    assert _build(benchmark_fixture, _argv(broken, out)) == 1
    err = capsys.readouterr().err
    assert "reason_template is not valid" in err and "a required rationale label is missing" in err
    assert GOLD_MARKER not in err and "tpl_other" not in err
    assert not out.exists() or not any(out.iterdir())


def test_a_used_conversation_is_refused_and_named(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path], tmp_path: Path,  # noqa: F811
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    used = json.loads(inputs["authoring"].read_text(encoding="utf-8"))["cases"][0]["conversation_id"]
    changed = dict(inputs, used=tmp_path / "used.txt")
    changed["used"].write_text(f"{used}\n", encoding="utf-8")
    assert _build(benchmark_fixture, _argv(changed, tmp_path / "out")) == 1
    assert f"conversation {used} is already used" in capsys.readouterr().err


def test_the_used_ids_file_is_required(benchmark_fixture: BenchmarkFixture, inputs: dict[str, Path], tmp_path: Path) -> None:  # noqa: F811
    argv = _argv(inputs, tmp_path / "out")
    index = argv.index("--used-ids-file")
    assert _build(benchmark_fixture, argv[:index] + argv[index + 2:]) == 2
    assert not (tmp_path / "out").exists()
