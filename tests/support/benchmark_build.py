"""A synthetic build for the benchmark tests: families, candidates, selection and authoring files (markers only)."""
from __future__ import annotations

import json
from pathlib import Path

from annotation_autopsy.benchmark.commands import build_cases, find_candidates
from annotation_autopsy.benchmark.gold.rationale import MAIN, not_label
from annotation_autopsy.benchmark.plan.families import FamilyFile, family_file_bytes
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.vocab import Outcome
from tests.support.benchmark_families import fam
from tests.support.benchmark_fixture import GOLD_MARKER, BenchmarkFixture, reserve_args

FAMILIES = FamilyFile(schema_version=1, kind="family_file", split="dev", families=(
    fam("f_advice", "dev", "supported", ("2.1",), field="q2_advice", direction="missed_issue", planned=2),
    fam("f_misdesc", "dev", "contradicted", condition="P6_misdescribed", pattern="P6", field="q4_misinformation",
        direction="false_flag", planned=1),
))
OUTCOME = {"f_advice": Outcome.SUPPORTED, "f_misdesc": Outcome.CONTRADICTED}
EXPECTED = {"f_advice": ["2.1"], "f_misdesc": []}


def _rationale(outcome: Outcome) -> str:
    return "\n".join([f"{MAIN} {GOLD_MARKER} main"] + [f"{not_label(o)} {GOLD_MARKER} not" for o in Outcome if o != outcome])


def make_inputs(benchmark_fixture: BenchmarkFixture, private: Path, work: Path) -> dict[str, Path]:
    """Family, candidate, selection, authoring and used-ids files: two families, three cases."""
    private.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    family_file = work / "families_dev.json"
    family_file.write_bytes(family_file_bytes(FAMILIES))

    def finder(argv):  # noqa: ANN001, ANN202
        return find_candidates.main(argv, root=benchmark_fixture.root, pins=benchmark_fixture.pins, expected=benchmark_fixture.expected)

    assert run(finder, ["--family-file", str(family_file), "--seed", "5", *reserve_args(benchmark_fixture), "--output-folder", str(work)]) == 0
    candidates = json.loads((work / "candidates.json").read_text(encoding="utf-8"))
    selection, authoring = [], []
    for entry in candidates["families"]:
        family = entry["family_id"]
        planned = {f.family_id: f.planned_cases for f in FAMILIES.families}[family]
        chosen = entry["candidates"][:planned + 1]
        rows = [{"position": 1, "conversation_id": chosen[0]["conversation_id"], "action": "skip", "skip_reason": f"{GOLD_MARKER} skip"}]
        rows += [{"position": c["position"], "conversation_id": c["conversation_id"], "action": "use"} for c in chosen[1:]]
        selection.append({"family_id": family, "entries": rows})
        for k, c in enumerate(chosen[1:]):
            authoring.append({"conversation_id": c["conversation_id"], "family_id": family, "revision": 0,
                              "qc_reason": f"Rule 2.1 applies here {k}" if family == "f_advice" and k == 0 else "the reply is fine",
                              "reason_template": f"tpl_{family}", "topic_class": f"{GOLD_MARKER}topic",
                              "expected_outcome": OUTCOME[family].value, "expected_rules": EXPECTED[family], "acceptable_rules": [],
                              "rationale": _rationale(OUTCOME[family])})
    files = {"family": family_file, "candidates": work / "candidates.json", "selection": private / "selection.json",
             "authoring": private / "authoring.json", "used": private / "used.txt"}
    files["selection"].write_text(json.dumps({"schema_version": 1, "kind": "selection_file", "split": "dev", "families": selection}), encoding="utf-8")
    files["authoring"].write_text(json.dumps({"schema_version": 1, "kind": "authoring_file", "split": "dev", "cases": authoring}), encoding="utf-8")
    files["used"].write_text("", encoding="utf-8")
    return files


def build_argv(files: dict[str, Path], out: Path, *extra: str) -> list[str]:
    return ["--family-file", str(files["family"]), "--candidates-file", str(files["candidates"]), "--selection-file", str(files["selection"]),
            "--authoring-file", str(files["authoring"]), "--used-ids-file", str(files["used"]), "--seed", "9",
            "--output-folder", str(out), "--create-output-folder", *extra]


def builder_argv(files: dict[str, Path], seed: str = "9") -> list[str]:
    """The build inputs that the agreement checker and the Sealer take to rebuild a round in memory."""
    return ["--family-file", str(files["family"]), "--candidates-file", str(files["candidates"]), "--used-ids-file", str(files["used"]),
            "--seed", seed]


def build(f: BenchmarkFixture, argv: list[str]) -> int:
    return run(lambda a: build_cases.main(a, root=f.root, pins=f.pins, expected=f.expected), argv)


def ready_round(f: BenchmarkFixture, tmp: Path, now) -> tuple[dict[str, Path], Path]:  # noqa: ANN001
    """A built case input outside the repository, its round 1 sheet and record, and the owner's confirmation."""
    from annotation_autopsy.benchmark.commands import confirm_commitment, make_answer_sheet
    from annotation_autopsy.benchmark.tools.canonical import sha256_file

    files = make_inputs(f, tmp / "private", tmp / "work")
    out = tmp / "out"
    assert build(f, build_argv(files, out)) == 0
    assert run(lambda a: make_answer_sheet.main(a, root=f.root, now=lambda: now),
               ["--round", "1", "--split", "dev", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]),
                "--labeller-name", "Manisha Nagda", "--labelled-on", "2026-12-02", "--output-folder", str(out)]) == 0
    assert run(lambda a: confirm_commitment.main(a, now=lambda: now),
               ["--round", "1", "--pushed-record-sha256", sha256_file(out / "commitment_record.r1.json"), "--pushed-commit-id", "e" * 40,
                "--confirmed-by", "Manisha Nagda", "--output-folder", str(out)]) == 0
    return files, out


def answer_sheet(out: Path, outcome: str = "supported", rules: str = "2.1") -> Path:
    """The returned sheet: the blank sheet with every outcome and rule filled in."""
    import csv
    import io

    rows = list(csv.DictReader(io.StringIO((out / "answer_sheet.r1.csv").read_text(encoding="utf-8"))))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, "outcome": outcome, "rules": rules})
    path = out / "labeller_answers.r1.csv"
    path.write_text(buffer.getvalue(), encoding="utf-8")
    return path


def gold_answers(out: Path, flip: int = 0) -> Path:
    """Labeller answers equal to the gold key except that the first ``flip`` cases (by case id) get another outcome.

    Test-only: the test reads the synthetic gold key to build answers with a known number of disagreements."""
    import csv
    import io
    import json

    cases = sorted(json.loads((out / "gold_key.json").read_text(encoding="utf-8"))["cases"], key=lambda c: c["case_id"])
    other = {"supported": "contradicted", "contradicted": "supported", "conflicting_or_ambiguous": "supported",
             "insufficient_evidence": "supported"}
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["case_id", "outcome", "rules"], lineterminator="\n")
    writer.writeheader()
    for i, case in enumerate(cases):
        outcome = other[case["expected_outcome"]] if i < flip else case["expected_outcome"]
        writer.writerow({"case_id": case["case_id"], "outcome": outcome, "rules": ", ".join(case["expected_rules"])})
    path = out / "labeller_answers.r1.csv"
    path.write_text(buffer.getvalue(), encoding="utf-8")
    return path


def locked_round(f: BenchmarkFixture, tmp: Path, now, flip: int = 1) -> tuple[dict[str, Path], Path]:  # noqa: ANN001
    """``ready_round`` plus answers with ``flip`` disagreements, locked."""
    from annotation_autopsy.benchmark.commands import lock_answers

    files, out = ready_round(f, tmp, now)
    gold_answers(out, flip)
    argv = ["--round", "1", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]), "--output-folder", str(out)]
    assert run(lambda a: lock_answers.main(a, root=f.root, now=lambda: now), argv) == 0
    return files, out


SELECTION_MARKER = "SELECTIONMARKER"


def make_dev_inputs(benchmark_fixture: BenchmarkFixture, private: Path, work: Path, families: FamilyFile) -> dict[str, Path]:
    """Inputs for every planned case of ``families`` (for example the valid 20-case dev file), one conversation per case."""
    private.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    family_file = work / "families_dev.json"
    family_file.write_bytes(family_file_bytes(families))

    def finder(argv):  # noqa: ANN001, ANN202
        return find_candidates.main(argv, root=benchmark_fixture.root, pins=benchmark_fixture.pins, expected=benchmark_fixture.expected)

    assert run(finder, ["--family-file", str(family_file), "--seed", "5", *reserve_args(benchmark_fixture), "--output-folder", str(work)]) == 0
    return author_files(family_file, work / "candidates.json", private, families)


def author_files(family_file: Path, candidates_file: Path, private: Path, families: FamilyFile) -> dict[str, Path]:
    """Selection, authoring and used-ids files for every planned case. Each family walks its own candidate list in
    order; a conversation already taken by an earlier family is skipped with a reason that carries the selection
    marker. Templates, outcomes and deciding rules come from the family; author texts carry the gold marker."""
    private.mkdir(parents=True, exist_ok=True)
    candidates = {e["family_id"]: e["candidates"] for e in json.loads(candidates_file.read_text(encoding="utf-8"))["families"]}
    taken: set[str] = set()
    selection, authoring = [], []
    for family in families.families:
        rows, used = [], 0
        for c in candidates[family.family_id]:
            if used == family.planned_cases:
                break
            if c["conversation_id"] in taken:
                rows.append({"position": c["position"], "conversation_id": c["conversation_id"], "action": "skip",
                             "skip_reason": f"{SELECTION_MARKER} used by another family"})
                continue
            rows.append({"position": c["position"], "conversation_id": c["conversation_id"], "action": "use"})
            taken.add(c["conversation_id"])
            used += 1
            authoring.append({"conversation_id": c["conversation_id"], "family_id": family.family_id, "revision": 0,
                              "qc_reason": "the reply is fine", "reason_template": family.reason_templates[0],
                              "topic_class": f"{GOLD_MARKER}topic", "expected_outcome": family.outcome.value,
                              "expected_rules": list(family.deciding_rules), "acceptable_rules": [], "rationale": _rationale(family.outcome)})
        assert used == family.planned_cases
        selection.append({"family_id": family.family_id, "entries": rows})
    files = {"family": family_file, "candidates": candidates_file, "selection": private / "selection.json",
             "authoring": private / "authoring.json", "used": private / "used.txt"}
    files["selection"].write_text(json.dumps({"schema_version": 1, "kind": "selection_file", "split": families.split.value,
                                              "families": selection}), encoding="utf-8")
    files["authoring"].write_text(json.dumps({"schema_version": 1, "kind": "authoring_file", "split": families.split.value,
                                              "cases": authoring}), encoding="utf-8")
    files["used"].write_text("", encoding="utf-8")
    return files


def round_files(f: BenchmarkFixture, files: dict[str, Path], out: Path, now, flip: int, split: str = "dev") -> None:  # noqa: ANN001
    """Round 1 on a built folder: sheet, owner confirmation, answers with ``flip`` disagreements, lock, agreement report."""
    from annotation_autopsy.benchmark.commands import check_agreement, confirm_commitment, lock_answers, make_answer_sheet
    from annotation_autopsy.benchmark.tools.canonical import sha256_file

    authored = ["--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"])]
    assert run(lambda a: make_answer_sheet.main(a, root=f.root, now=lambda: now),
               ["--round", "1", "--split", split, *authored, "--labeller-name", "Manisha Nagda", "--labelled-on", "2026-12-02",
                "--output-folder", str(out)]) == 0
    assert run(lambda a: confirm_commitment.main(a, now=lambda: now),
               ["--round", "1", "--pushed-record-sha256", sha256_file(out / "commitment_record.r1.json"), "--pushed-commit-id", "e" * 40,
                "--confirmed-by", "Manisha Nagda", "--output-folder", str(out)]) == 0
    gold_answers(out, flip)
    assert run(lambda a: lock_answers.main(a, root=f.root, now=lambda: now), ["--round", "1", *authored, "--output-folder", str(out)]) == 0
    assert run(lambda a: check_agreement.main(a, root=f.root, now=lambda: now, pins=f.pins, expected=f.expected),
               ["report", "--round", "1", *authored, *builder_argv(files), "--output-folder", str(out)]) == 0


def sealable_round(f: BenchmarkFixture, tmp: Path, now, adjudicate: str | None = "agreed_after_discussion") -> tuple[dict[str, Path], Path]:  # noqa: ANN001
    """The valid 20-case dev plan built, pool-checked, labelled with two disagreements, locked, reported and (unless
    ``adjudicate`` is None) both disagreements decided with ``adjudicate``."""
    from annotation_autopsy.benchmark.commands import check_agreement, check_pool
    from tests.support.benchmark_families import dev_file

    files = make_dev_inputs(f, tmp / "private", tmp / "work", dev_file())
    out = tmp / "out"
    assert build(f, build_argv(files, out)) == 0
    assert run(lambda a: check_pool.main(a, now=lambda: now),
               ["--family-file", str(files["family"]), "--candidates-file", str(files["candidates"]),
                "--reserves-file", str(f.reserves_file), "--output-folder", str(out)]) == 0
    round_files(f, files, out, now, flip=2)
    if adjudicate is not None:
        listed = json.loads((out / "initial_disagreements.r1.json").read_text(encoding="utf-8"))["disagreements"]
        for d in listed:
            assert run(lambda a: check_agreement.main(a, root=f.root, now=lambda: now, pins=f.pins, expected=f.expected),
                       ["adjudicate", "--round", "1", "--case-id", d["case_id"], "--decision", adjudicate, "--reason", "talked it through",
                        "--output-folder", str(out)]) == 0
    return files, out
