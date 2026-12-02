"""End-to-end dev flow on the synthetic fixture (dev-benchmark-tools task 27.1; Req 16.8, 19.6, 19.7, 19.9, 20.6, 23.1,
24.7, 25.12, 28.8, 28.9).

The valid 20-case dev plan runs through every script. The author files stay in a temporary folder outside the
fixture repository; the round files are written to a folder inside it, so the gold key is withheld until a verified
lock. Round 1 ends with one disagreement agreed after discussion and one case rewritten; round 2 is started for the
rewritten case and then invalidated after an author file is edited; round 3 labels every case blind again, is locked,
agreed and sealed, and the seal verifies. Every step's printed output is scanned for the gold, selection and
demographic markers. Only synthetic content is used; no real dev case is created.
"""
from __future__ import annotations

import csv
import importlib
import io
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.plan.families import family_file_bytes
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_build import SELECTION_MARKER, author_files
from tests.support.benchmark_families import dev_file
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, GOLD_MARKER, BenchmarkFixture, benchmark_fixture, reserve_args  # noqa: F401
from tests.support.protected_scan import offending_labels

NOW = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
MARKERS = (GOLD_MARKER, SELECTION_MARKER, DEMOGRAPHIC_MARKER)


class Flow:
    def __init__(self, f: BenchmarkFixture, tmp: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.f, self.tmp, self.capsys = f, tmp, capsys
        self.root = f.root
        self.folder = f.root / "benchmark" / "dev_e2e"   # inside the fixture repository
        self.private = tmp / "private"                    # outside it
        self.printed: dict[str, str] = {}
        self.files: dict[str, Path] = {}

    def call(self, label: str, module: str, argv: list[str], expect: int = 0, **kwargs: object) -> str:
        main = importlib.import_module(f"annotation_autopsy.benchmark.commands.{module}").main
        self.capsys.readouterr()
        code = run(lambda a: main(a, **kwargs), argv)
        captured = self.capsys.readouterr()
        self.printed[label] = captured.out + captured.err
        assert code == expect, (label, captured.err)
        return captured.out + captured.err

    def fixture_kwargs(self) -> dict[str, object]:
        return {"root": self.root, "pins": self.f.pins, "expected": self.f.expected}

    def authored(self) -> list[str]:
        return ["--authoring-file", str(self.files["authoring"]), "--selection-file", str(self.files["selection"])]

    def build(self, label: str, out: Path, *extra: str) -> str:
        argv = ["--family-file", str(self.files["family"]), "--candidates-file", str(self.files["candidates"]), *self.authored(),
                "--used-ids-file", str(self.files["used"]), "--seed", "9", "--output-folder", str(out), "--create-output-folder", *extra]
        return self.call(label, "build_cases", argv, **self.fixture_kwargs())

    def start_round(self, n: int) -> None:
        self.call(f"sheet_r{n}", "make_answer_sheet", ["--round", str(n), "--split", "dev", *self.authored(), "--labeller-name",
                                                       "Manisha Nagda", "--labelled-on", "2026-12-02", "--output-folder", str(self.folder)],
                  root=self.root, now=lambda: NOW)
        record = sha256_file(self.folder / f"commitment_record.r{n}.json")
        self.call(f"confirm_r{n}", "confirm_commitment", ["--round", str(n), "--pushed-record-sha256", record, "--pushed-commit-id", "e" * 40,
                                                          "--confirmed-by", "Manisha Nagda", "--output-folder", str(self.folder)], now=lambda: NOW)

    def answer(self, n: int, outcomes: dict[str, tuple[str, list[str]]]) -> None:
        """The labeller's returned sheet for round ``n``: one row per case of the round's blank sheet."""
        rows = list(csv.DictReader(io.StringIO((self.folder / f"answer_sheet.r{n}.csv").read_text(encoding="utf-8"))))
        assert all(r["outcome"] == "" and r["rules"] == "" for r in rows)
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            outcome, rules = outcomes[row["case_id"]]
            writer.writerow({**row, "outcome": outcome, "rules": ", ".join(rules)})
        (self.folder / f"labeller_answers.r{n}.csv").write_text(buffer.getvalue(), encoding="utf-8")

    def lock(self, n: int, expect: int = 0) -> str:
        return self.call(f"lock_r{n}", "lock_answers", ["--round", str(n), *self.authored(), "--output-folder", str(self.folder)], expect,
                         root=self.root, now=lambda: NOW)

    def builder(self) -> list[str]:
        return ["--family-file", str(self.files["family"]), "--candidates-file", str(self.files["candidates"]), "--used-ids-file",
                str(self.files["used"]), "--seed", "9"]

    def agreement(self, label: str, *argv: str, expect: int = 0) -> str:
        extra = self.builder() if argv and argv[0] == "report" else []
        return self.call(label, "check_agreement", [*argv, *extra], expect, root=self.root, now=lambda: NOW, pins=self.f.pins,
                         expected=self.f.expected)


def _gold(folder: Path) -> dict[str, dict]:
    return {c["case_id"]: c for c in json.loads((folder / "gold_key.json").read_text(encoding="utf-8"))["cases"]}


def _other(outcome: str) -> str:
    return "contradicted" if outcome == "supported" else "supported"


def test_the_dev_flow_from_families_to_a_verified_seal(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    flow = Flow(f, tmp_path, capsys)
    flow.folder.mkdir(parents=True)
    family = flow.folder / "families_dev.json"
    family.write_bytes(family_file_bytes(dev_file()))
    flow.call("validate", "validate_families", ["--family-file", str(family), "--output-folder", str(flow.folder)], root=flow.root)
    flow.call("candidates", "find_candidates", ["--family-file", str(family), "--seed", "5", *reserve_args(f),
                                                 "--output-folder", str(flow.folder)],
              **flow.fixture_kwargs())
    flow.files = author_files(family, flow.folder / "candidates.json", flow.private, dev_file())
    flow.call("pool", "check_pool", ["--family-file", str(family), "--candidates-file", str(flow.files["candidates"]),
                                     "--reserves-file", str(f.reserves_file), "--output-folder", str(flow.folder)], now=lambda: NOW)
    conversation = json.loads(flow.files["selection"].read_text(encoding="utf-8"))["families"][0]["entries"][0]["conversation_id"]
    tree = sorted(p.name for p in flow.folder.iterdir())
    flow.call("show", "show", ["--conversation-id", conversation], **flow.fixture_kwargs())
    assert sorted(p.name for p in flow.folder.iterdir()) == tree

    # Outside the repository the gold key is written and the leak check passes; inside it is withheld (Req 19.6, 16.10).
    outside = tmp_path / "outside_r1"
    assert "gold key written; inside the repository: False" in flow.build("build_outside", outside)
    assert json.loads((outside / "leak_check_report.json").read_text(encoding="utf-8"))["status"] == "pass"
    assert "gold key withheld; inside the repository: True" in flow.build("build_inside", flow.folder)
    assert not (flow.folder / "gold_key.json").exists()
    assert json.loads((flow.folder / "leak_check_report.json").read_text(encoding="utf-8"))["status"] == "deferred"
    assert (flow.folder / "case_input.json").read_bytes() == (outside / "case_input.json").read_bytes()

    # Round 1: blind labels with two disagreements, lock, gold written under the verified lock.
    gold = _gold(outside)
    first, second = sorted(gold)[:2]
    flow.start_round(1)
    flow.answer(1, {c: ((_other(g["expected_outcome"]) if c in (first, second) else g["expected_outcome"]), g["expected_rules"])
                    for c, g in gold.items()})
    flow.lock(1)
    assert "gold key written; inside the repository: True" in flow.build("rebuild_r1", flow.folder, "--round", "1", "--overwrite")
    assert json.loads((flow.folder / "leak_check_report.json").read_text(encoding="utf-8"))["status"] == "pass"
    out = flow.agreement("report_r1", "report", "--round", "1", *flow.authored(), "--output-folder", str(flow.folder))
    assert "2 initial disagreements" in out
    flow.agreement("agreed_r1", "adjudicate", "--round", "1", "--case-id", first, "--decision", "agreed_after_discussion", "--reason",
                   "the labeller read rule 2.1 again", "--output-folder", str(flow.folder))
    flow.agreement("rewritten_r1", "adjudicate", "--round", "1", "--case-id", second, "--decision", "rewritten", "--reason",
                   "the qc reason pointed at the wrong turn", "--output-folder", str(flow.folder))
    out = flow.agreement("report_r1_after", "report", "--round", "1", *flow.authored(), "--output-folder", str(flow.folder), "--overwrite")
    assert "1 rewritten" in out and "a new round is needed before sealing: True" in out
    round_one = {p.name: p.read_bytes() for p in flow.folder.glob("*.r1.*")}

    # The rewrite: same conversation and rater, a new revision, QC reason and gold judgements, so a new case id (Req 24.3).
    authoring = json.loads(flow.files["authoring"].read_text(encoding="utf-8"))
    entry = next(e for e in authoring["cases"] if e["conversation_id"] == gold[second]["conversation_id"])
    entry.update(revision=1, qc_reason="the reply gives the advice the rule allows")
    flow.files["authoring"].write_text(json.dumps(authoring), encoding="utf-8")
    flow.build("build_r2_outside", tmp_path / "outside_r2")
    flow.build("build_r2", flow.folder, "--overwrite")
    gold_r2 = _gold(tmp_path / "outside_r2")
    assert second not in gold_r2 and first in gold_r2 and len(gold_r2) == 20
    assert (flow.folder / "gold_key.json").exists() and second in _gold(flow.folder)   # the stale round 1 key stays until a rebuild
    flow.start_round(2)
    assert {p.name: p.read_bytes() for p in flow.folder.glob("*.r1.*")} == round_one

    # Round 2 turns invalid: the author file changes after the record; every later step refuses; the round is logged.
    flow.answer(2, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold_r2.items()})
    flow.files["authoring"].write_bytes(flow.files["authoring"].read_bytes() + b" ")
    assert "lock refused, authoring_file_changed" in flow.lock(2, expect=3)
    flow.agreement("invalidate_r2", "invalidate-round", "--round", "2", "--reason", "authoring file edited after the record was pushed",
                   "--output-folder", str(flow.folder))
    round_two = {p.name: p.read_bytes() for p in flow.folder.glob("*.r2.*")}

    # Round 3: a new record and a fresh blank sheet for every case; nothing is copied from an earlier round.
    flow.build("build_r3", flow.folder, "--overwrite")
    flow.start_round(3)
    blank = list(csv.DictReader(io.StringIO((flow.folder / "answer_sheet.r3.csv").read_text(encoding="utf-8"))))
    assert sorted(r["case_id"] for r in blank) == sorted(gold_r2) and all(r["outcome"] == r["rules"] == "" for r in blank)
    flow.answer(3, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold_r2.items()})
    flow.lock(3)
    flow.build("rebuild_r3", flow.folder, "--round", "3", "--overwrite")
    assert set(_gold(flow.folder)) == set(gold_r2)
    out = flow.agreement("report_r3", "report", "--round", "3", *flow.authored(), "--output-folder", str(flow.folder))
    assert "raw 1.0000" in out and "0 initial disagreements" in out
    assert {p.name: p.read_bytes() for p in flow.folder.glob("*.r1.*")} == round_one
    assert {p.name: p.read_bytes() for p in flow.folder.glob("*.r2.*")} == round_two

    # Seal round 3 and verify; an earlier round cannot be sealed.
    bench = f.root / "benchmark"
    seal = ["--split", "dev", "--work-folder", str(flow.folder), "--family-file", str(family), "--candidates-file",
            str(flow.files["candidates"]), "--reserves-file", str(f.reserves_file), *flow.authored(), "--used-ids-file",
            str(flow.files["used"]), "--seed", "9", "--output-folder", str(bench)]
    assert "later_round_exists" in flow.call("seal_r1", "seal_split", ["--round", "1", *seal], 1, **flow.fixture_kwargs(), now=lambda: NOW)
    assert "dev sealed with 20 cases" in flow.call("seal_r3", "seal_split", ["--round", "3", *seal], **flow.fixture_kwargs(), now=lambda: NOW)
    verify = flow.call("verify", "seal_split", ["--split", "dev", "--verify", "--folder", str(flow.folder), "--hashes-file",
                                                str(bench / "split_hashes.md")])
    assert verify.count("matches the sealed hash: True") == 2

    for label, text in flow.printed.items():
        for marker in MARKERS:
            assert marker not in text, f"{marker} printed by {label}"
    assert offending_labels(flow.printed) == []
    shutil.rmtree(flow.private)


def test_a_gold_key_left_from_an_earlier_build_is_never_used(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    """A gold judgement changes with the revision unchanged, so the case ids stay the same. The build inside the
    repository withholds the new gold key and leaves the old one in place. After the new round is locked, the
    agreement checker and the Sealer refuse that old key until it is rebuilt under the verified lock."""
    from tests.support.benchmark_build import make_inputs

    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    flow = Flow(f, tmp_path, capsys)
    flow.folder.mkdir(parents=True)
    flow.files = make_inputs(f, flow.private, flow.folder)
    flow.build("build_outside", tmp_path / "outside")
    flow.build("build_inside", flow.folder)
    gold = _gold(tmp_path / "outside")
    flow.start_round(1)
    flow.answer(1, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold.items()})
    flow.lock(1)
    flow.build("rebuild_r1", flow.folder, "--round", "1", "--overwrite")
    old_key = (flow.folder / "gold_key.json").read_bytes()
    flow.agreement("report_r1", "report", "--round", "1", *flow.authored(), "--output-folder", str(flow.folder))

    authoring = json.loads(flow.files["authoring"].read_text(encoding="utf-8"))
    authoring["cases"][0]["rationale"] = authoring["cases"][0]["rationale"].replace("main", "main, read again")
    flow.files["authoring"].write_text(json.dumps(authoring), encoding="utf-8")
    flow.build("build_r2", flow.folder, "--overwrite")
    assert (flow.folder / "gold_key.json").read_bytes() == old_key and set(_gold(flow.folder)) == set(gold)
    flow.start_round(2)
    flow.answer(2, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold.items()})
    flow.lock(2)
    out = flow.agreement("report_r2_stale", "report", "--round", "2", *flow.authored(), "--output-folder", str(flow.folder), expect=3)
    assert "gold key refused, gold_key_stale: gold_key.json" in out and not (flow.folder / "agreement_report.r2.json").exists()
    bench = tmp_path / "bench"
    bench.mkdir()
    seal = ["--split", "dev", "--round", "2", "--work-folder", str(flow.folder), "--family-file", str(flow.files["family"]),
            "--candidates-file", str(flow.files["candidates"]), "--reserves-file", str(flow.f.reserves_file), *flow.authored(),
            "--used-ids-file", str(flow.files["used"]), "--seed", "9", "--output-folder", str(bench)]
    assert "seal check failed: gold_key_stale" in flow.call("seal_stale", "seal_split", seal, 1, **flow.fixture_kwargs(), now=lambda: NOW)

    flow.build("rebuild_r2", flow.folder, "--round", "2", "--overwrite")
    assert (flow.folder / "gold_key.json").read_bytes() != old_key
    flow.agreement("report_r2", "report", "--round", "2", *flow.authored(), "--output-folder", str(flow.folder))
    for label, text in flow.printed.items():
        for marker in MARKERS:
            assert marker not in text, f"{marker} printed by {label}"


def test_a_rebuild_under_the_lock_writes_only_the_committed_gold_key(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                        capsys: pytest.CaptureFixture[str]) -> None:
    """A rebuild under a verified lock whose generated gold key differs from the committed hash (here, another seed)
    is refused before anything is written."""
    from tests.support.benchmark_build import make_inputs

    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    flow = Flow(f, tmp_path, capsys)
    flow.folder.mkdir(parents=True)
    flow.files = make_inputs(f, flow.private, flow.folder)
    flow.build("build_outside", tmp_path / "outside")
    flow.build("build_inside", flow.folder)
    gold = _gold(tmp_path / "outside")
    flow.start_round(1)
    flow.answer(1, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold.items()})
    flow.lock(1)
    before = {p.name: p.read_bytes() for p in flow.folder.iterdir() if p.is_file()}
    main = importlib.import_module("annotation_autopsy.benchmark.commands.build_cases").main
    argv = ["--family-file", str(flow.files["family"]), "--candidates-file", str(flow.files["candidates"]), *flow.authored(),
            "--used-ids-file", str(flow.files["used"]), "--seed", "8", "--output-folder", str(flow.folder), "--round", "1", "--overwrite"]
    capsys.readouterr()
    assert run(lambda a: main(a, **flow.fixture_kwargs()), argv) == 3
    assert "gold key refused, gold_key_differs_from_commitment" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in flow.folder.iterdir() if p.is_file()} == before
    flow.build("rebuild_r1", flow.folder, "--round", "1", "--overwrite")
    assert (flow.folder / "gold_key.json").read_bytes() == (tmp_path / "outside" / "gold_key.json").read_bytes()


def test_a_wrong_gold_hash_written_before_the_commitment_never_lets_a_gold_key_through(benchmark_fixture: BenchmarkFixture,  # noqa: F811
                                                                                         tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    """Before the sheet step, only ``generated_gold_key_sha256`` in the build report is replaced, by the hash of a
    forged gold key; the author-file and case-input hashes stay correct, so the record commits the forged hash. After
    the lock the forged key is placed in the folder. The rebuild from the committed author files disagrees with the
    committed hash, so the agreement checker and the Sealer refuse without reading the gold key, and a rebuild under
    the lock refuses to write."""
    from annotation_autopsy.benchmark.commands import check_agreement, seal_split
    from annotation_autopsy.benchmark.tools.canonical import sha256_bytes
    from tests.support.benchmark_build import make_inputs

    f = benchmark_fixture.copy_to(tmp_path / "fixture")
    flow = Flow(f, tmp_path, capsys)
    flow.folder.mkdir(parents=True)
    flow.files = make_inputs(f, flow.private, flow.folder)
    flow.build("build_outside", tmp_path / "outside")
    flow.build("build_inside", flow.folder)
    gold = _gold(tmp_path / "outside")
    forged = json.loads((tmp_path / "outside" / "gold_key.json").read_text(encoding="utf-8"))
    forged["cases"][0]["expected_outcome"] = "insufficient_evidence"
    forged_bytes = (json.dumps(forged, indent=2, sort_keys=True) + "\n").encode("utf-8")
    report = json.loads((flow.folder / "build_report.json").read_text(encoding="utf-8"))
    report["generated_gold_key_sha256"] = sha256_bytes(forged_bytes)
    (flow.folder / "build_report.json").write_text(json.dumps(report), encoding="utf-8")
    flow.start_round(1)
    assert json.loads((flow.folder / "commitment_record.r1.json").read_text(encoding="utf-8"))["gold_key_sha256"] == sha256_bytes(forged_bytes)
    flow.answer(1, {c: (g["expected_outcome"], g["expected_rules"]) for c, g in gold.items()})
    flow.lock(1)
    (flow.folder / "gold_key.json").write_bytes(forged_bytes)

    def forbidden(*_: object) -> None:
        raise AssertionError("the gold key was read")
    monkeypatch.setattr(check_agreement, "read_gold_key", forbidden)
    monkeypatch.setattr(seal_split, "read_gold_key", forbidden)
    out = flow.agreement("report_forged", "report", "--round", "1", *flow.authored(), "--output-folder", str(flow.folder), expect=3)
    assert "gold key refused, committed_gold_hash_wrong: gold_key.json" in out and not (flow.folder / "agreement_report.r1.json").exists()
    bench = tmp_path / "bench"
    bench.mkdir()
    seal = ["--split", "dev", "--round", "1", "--work-folder", str(flow.folder), "--family-file", str(flow.files["family"]),
            "--candidates-file", str(flow.files["candidates"]), "--reserves-file", str(flow.f.reserves_file), *flow.authored(),
            "--used-ids-file", str(flow.files["used"]), "--seed", "9", "--output-folder", str(bench)]
    assert "seal check failed: committed_gold_hash_wrong" in flow.call("seal_forged", "seal_split", seal, 1, **flow.fixture_kwargs(),
                                                                        now=lambda: NOW)
    before = {p.name: p.read_bytes() for p in flow.folder.iterdir() if p.is_file()}
    main = importlib.import_module("annotation_autopsy.benchmark.commands.build_cases").main
    argv = ["--family-file", str(flow.files["family"]), "--candidates-file", str(flow.files["candidates"]), *flow.authored(),
            "--used-ids-file", str(flow.files["used"]), "--seed", "9", "--output-folder", str(flow.folder), "--round", "1", "--overwrite"]
    capsys.readouterr()
    assert run(lambda a: main(a, **flow.fixture_kwargs()), argv) == 3
    assert "gold_key_differs_from_commitment" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in flow.folder.iterdir() if p.is_file()} == before
