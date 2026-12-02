"""The dev workflow as a list of script steps, run in process or each in its own Python process (task 25.1).

Each step names a command module, the keyword arguments its ``main`` takes besides ``argv`` (the fixture root, pins
and expectations, a fixed clock) and a function that gives the argument list when the step runs. ``after`` hooks do
what the people do between steps (write the author files, return the labeller answers). The subprocess runner
pickles the fixture pins and expectations and starts ``python -c`` with a small driver that calls ``cli.run``.
"""
from __future__ import annotations

import json
import os
import pickle
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.plan.families import FamilyFile, family_file_bytes
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from tests.support.benchmark_build import author_files, gold_answers
from tests.support.benchmark_fixture import BenchmarkFixture

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)


@dataclass
class Walk:
    f: BenchmarkFixture
    tmp: Path
    families: FamilyFile
    files: dict[str, Path] = field(default_factory=dict)

    @property
    def work(self) -> Path:
        return self.tmp / "work"

    @property
    def out(self) -> Path:
        return self.tmp / "out"

    @property
    def bench(self) -> Path:
        return self.tmp / "benchmark"

    @property
    def reserves_file(self) -> Path:
        return self.bench / "conversation_reserves.json"

    def reserve(self) -> list[str]:
        return ["--reserves-file", str(self.reserves_file), "--reserve", "dev"]

    def authored(self) -> list[str]:
        return ["--authoring-file", str(self.files["authoring"]), "--selection-file", str(self.files["selection"])]

    def builder(self) -> list[str]:
        return ["--family-file", str(self.files["family"]), "--candidates-file", str(self.files["candidates"]), "--used-ids-file",
                str(self.files["used"]), "--seed", "9"]

    def disagreement(self, k: int) -> str:
        return json.loads((self.out / "initial_disagreements.r1.json").read_text(encoding="utf-8"))["disagreements"][k]["case_id"]

    def first_conversation(self) -> str:
        return json.loads(self.files["selection"].read_text(encoding="utf-8"))["families"][0]["entries"][0]["conversation_id"]


@dataclass(frozen=True)
class Step:
    label: str
    module: str
    kwargs: tuple[str, ...]
    argv: Callable[[Walk], list[str]]
    after: Callable[[Walk], None] | None = None
    read_only: bool = False


def _start(w: Walk) -> None:
    w.work.mkdir(parents=True, exist_ok=True)
    w.bench.mkdir(parents=True, exist_ok=True)
    (w.work / "families_dev.json").write_bytes(family_file_bytes(w.families))
    w.files = {"family": w.work / "families_dev.json", "candidates": w.work / "candidates.json"}


def _authors(w: Walk) -> None:
    w.files = author_files(w.files["family"], w.files["candidates"], w.tmp / "private", w.families)


STEPS: tuple[Step, ...] = (
    Step("make_reserves", "make_reserves", ("root", "pins", "expected"),
         lambda w: ["--seed", "11", "--dev-count", str(w.f.expected.conversations - 1), "--output-folder", str(w.bench)]),
    Step("validate_families", "validate_families", ("root",),
         lambda w: ["--family-file", str(w.files["family"]), "--output-folder", str(w.work)]),
    Step("find_candidates", "find_candidates", ("root", "pins", "expected"),
         lambda w: ["--family-file", str(w.files["family"]), "--seed", "5", *w.reserve(), "--output-folder", str(w.work)],
         after=_authors),
    Step("check_pool", "check_pool", ("now",),
         lambda w: ["--family-file", str(w.files["family"]), "--candidates-file", str(w.files["candidates"]),
                    "--reserves-file", str(w.reserves_file), "--output-folder", str(w.out), "--create-output-folder"]),
    Step("show", "show", ("root", "pins", "expected"), lambda w: ["--conversation-id", w.first_conversation()], read_only=True),
    Step("build_cases", "build_cases", ("root", "pins", "expected"),
         lambda w: ["--family-file", str(w.files["family"]), "--candidates-file", str(w.files["candidates"]), *w.authored(),
                    "--used-ids-file", str(w.files["used"]), "--seed", "9", "--output-folder", str(w.out)]),
    Step("make_answer_sheet", "make_answer_sheet", ("root", "now"),
         lambda w: ["--round", "1", "--split", "dev", *w.authored(), "--labeller-name", "Manisha Nagda", "--labelled-on", "2026-12-02",
                    "--output-folder", str(w.out)]),
    Step("confirm_commitment", "confirm_commitment", ("now",),
         lambda w: ["--round", "1", "--pushed-record-sha256", sha256_file(w.out / "commitment_record.r1.json"), "--pushed-commit-id",
                    "e" * 40, "--confirmed-by", "Manisha Nagda", "--output-folder", str(w.out)],
         after=lambda w: gold_answers(w.out, 2) and None),
    Step("lock_answers", "lock_answers", ("root", "now"), lambda w: ["--round", "1", *w.authored(), "--output-folder", str(w.out)]),
    Step("check_agreement_report", "check_agreement", ("root", "now", "pins", "expected"),
         lambda w: ["report", "--round", "1", *w.authored(), *w.builder(), "--output-folder", str(w.out)]),
    Step("check_agreement_print", "check_agreement", ("root", "now", "pins", "expected"),
         lambda w: ["report", "--round", "1", *w.authored(), *w.builder(), "--print", "--folder", str(w.out)], read_only=True),
    Step("adjudicate_first", "check_agreement", ("root", "now"),
         lambda w: ["adjudicate", "--round", "1", "--case-id", w.disagreement(0), "--decision", "agreed_after_discussion", "--reason",
                    "talked it through", "--output-folder", str(w.out)]),
    Step("adjudicate_second", "check_agreement", ("root", "now"),
         lambda w: ["adjudicate", "--round", "1", "--case-id", w.disagreement(1), "--decision", "agreed_after_discussion", "--reason",
                    "talked it through", "--output-folder", str(w.out)]),
    Step("seal_split", "seal_split", ("root", "pins", "expected", "now"),
         lambda w: ["--split", "dev", "--round", "1", "--work-folder", str(w.out), "--family-file", str(w.files["family"]),
                    "--candidates-file", str(w.files["candidates"]), "--reserves-file", str(w.reserves_file), *w.authored(),
                    "--used-ids-file", str(w.files["used"]), "--seed", "9", "--output-folder", str(w.bench)]),
    Step("seal_verify", "seal_split", (),
         lambda w: ["--split", "dev", "--verify", "--folder", str(w.out), "--hashes-file", str(w.bench / "split_hashes.md")], read_only=True),
)
COMMAND_MODULES = frozenset(s.module for s in STEPS)


def kwargs_for(step: Step, f: BenchmarkFixture) -> dict[str, object]:
    values = {"root": f.root, "pins": f.pins, "expected": f.expected, "now": lambda: NOW}
    return {k: values[k] for k in step.kwargs}


def start(f: BenchmarkFixture, tmp: Path, families: FamilyFile) -> Walk:
    walk = Walk(f, tmp, families)
    _start(walk)
    return walk


DRIVER = """
import importlib, json, pickle, sys
from datetime import datetime
from annotation_autopsy.benchmark.tools.cli import run
spec = json.loads(sys.argv[1])
with open(spec["pickle"], "rb") as handle:
    pins, expected = pickle.load(handle)
values = {"root": __import__("pathlib").Path(spec["root"]), "pins": pins, "expected": expected,
          "now": lambda: datetime.fromisoformat(spec["now"])}
module = importlib.import_module("annotation_autopsy.benchmark.commands." + spec["module"])
if spec.get("break"):
    def broken(*args, **kwargs):
        raise RuntimeError(spec["break_text"])
    setattr(module, spec["break"], broken)
kwargs = {k: values[k] for k in spec["kwargs"]}
raise SystemExit(run(lambda a: module.main(a, **kwargs), spec["argv"]))
"""


def run_in_process_of_its_own(step: Step, walk: Walk, argv: list[str], broken: tuple[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    store = walk.tmp / "fixture_values.pickle"
    if not store.exists():
        store.write_bytes(pickle.dumps((walk.f.pins, walk.f.expected)))
    spec = {"pickle": str(store), "root": str(walk.f.root), "now": NOW.isoformat(), "module": step.module, "kwargs": list(step.kwargs),
            "argv": argv, **({"break": broken[0], "break_text": broken[1]} if broken else {})}
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)])}
    return subprocess.run([sys.executable, "-c", DRIVER, json.dumps(spec)], capture_output=True, text=True, cwd=walk.tmp, env=env,
                          timeout=170, check=False)
