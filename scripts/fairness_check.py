"""The Stage 5 fairness check, run once after the freeze (pattern-analysis tasks 5.10 and 5.13; Requirement 8).

RESEARCH ONLY. This script is the only importer of ``annotation_autopsy.research.fairness_check``. The method
is ``experiments/fairness_check/protocol.md``, fixed in the Freeze_Record.

Two steps, in this order, after every other Stage 5 evaluation step (``predict``, ``join`` and ``real`` for each
of the five datasets), each an evaluation step that first verifies the Freeze_Record and every earlier
Evaluation_Record line (``patterns.freeze.check_evaluation_step``) and refuses with the name of each changed item:

``verify-splits``  refused until every other evaluation step is recorded. Then the split verification reruns
                   (R8.9): the DICES-350 worker split is rebuilt into a temporary folder and compared byte for byte with ``data/cohorts/dices350_worker_split.json``; the
                   Measuring Hate Speech split is checked by ``verify_study_generation.py --generator split``.
                   Both must match. One Evaluation_Record line (step ``split_verification``) records the verified
                   split files. Nothing else is written.
``run``            refused until that line exists and while any fairness result exists. Loads every worker of
                   DICES-350 and Measuring Hate Speech (group ``all``) with the frozen T3 references, runs the
                   applicable Detectors (DICES-350: T1, T2, T3, T5, L1, L3; Measuring Hate Speech: L1), and writes
                   ``experiments/fairness_check/results/<dataset_id>.json`` for DICES-350 (cohorts ``retained_104``
                   and ``all_123``) and Measuring Hate Speech (``all``), with the group keys only in the gitignored
                   ``data/processed/fairness_check/``. Then it appends exactly one Evaluation_Record line (step
                   ``fairness_check``) holding the path and SHA-256 of both result files.

Exit codes: 0 done; 2 an input is missing or invalid, or the attribute rows repeat or conflict; 3 refused (the
frozen state does not hold, a step is out of order, or a result already exists); 4 a split verification rerun
does not match.

``run`` also stops, writing no result, when a worker of an attribute file has no pattern data (the IDs go only
to the gitignored folder); a pattern-data worker with no attribute row is in the missing group of every attribute.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import build_dices_split  # noqa: E402
import verify_study_generation  # noqa: E402
from evaluate_patterns import JOIN_STEP, REAL_DATASETS  # noqa: E402
from annotation_autopsy.patterns.detectors import detect  # noqa: E402
from annotation_autopsy.patterns.freeze import (  # noqa: E402
    FreezeError,
    append_evaluation_line,
    check_evaluation_step,
    read_evaluation_record,
)
from annotation_autopsy.patterns.real_data import APPLICABLE, LOADERS, DataCheckError, RealData, view_for, with_t3_references  # noqa: E402
from annotation_autopsy.patterns.rules import RULES_PATH, RulesError, as_definitions, read_rules  # noqa: E402
from annotation_autopsy.research.fairness_check import (  # noqa: E402
    DICES_COLUMNS,
    MHS_COLUMNS,
    FairnessError,
    WorkerOutcome,
    check_attributes,
    check_worker_sets,
    fairness_rows,
    read_attributes,
    write_outputs,
)
from annotation_autopsy.simulation.patterns import DEFINITION_IDS  # noqa: E402
from annotation_autopsy.simulation.plan import PLAN_PATH, PlanError, read_plan  # noqa: E402

EXIT_OK, EXIT_FAILED, EXIT_REFUSED, EXIT_MISMATCH = 0, 2, 3, 4
SPLIT_STEP, FAIRNESS_STEP = "split_verification", "fairness_check"
DATASETS: tuple[str, ...] = ("dices350", "measuring_hate_speech")
ATTRIBUTES: dict[str, Sequence[str]] = {"dices350": tuple(DICES_COLUMNS), "measuring_hate_speech": tuple(MHS_COLUMNS)}
DICES_SPLIT = Path("data") / "cohorts" / "dices350_worker_split.json"
MHS_SPLIT_FILES = (
    Path("data") / "processed" / "measuring_hate_speech" / "split-v1" / "worker_split.json",
    Path("data") / "study_datasets" / "measuring_hate_speech" / "plans" / "split-v1" / "hash_record.json",
)
RESULTS = Path("experiments") / "fairness_check" / "results"
# Every other Stage 5 evaluation step comes first (protocol, order of steps).
EVALUATION_STEPS: tuple[str, ...] = ("predict", JOIN_STEP, *(f"real_{d}" for d in REAL_DATASETS))
PRIVATE = Path("data") / "processed" / "fairness_check"
T3_REFERENCE = Path("data") / "pattern_analysis" / "t3_reference_{dataset}.json"


class StepOrderError(ValueError):
    """A step ran out of order, or a result already exists."""


class SplitMismatchError(ValueError):
    """A split verification rerun does not match the files on disk."""


# ---------------------------------------------------------------- verify-splits


def verify_splits(root: Path) -> Mapping[str, object]:
    check_evaluation_step(root)
    steps = [entry["step"] for entry in read_evaluation_record(root)]
    if SPLIT_STEP in steps:
        raise StepOrderError("the split verification reruns are already recorded")
    waiting = [step for step in EVALUATION_STEPS if step not in steps]
    if waiting:
        raise StepOrderError("the other evaluation steps come first; not yet recorded: " + ", ".join(waiting))
    with tempfile.TemporaryDirectory(prefix="dices_split_rerun_") as folder:
        code = build_dices_split.main(["--repo-root", str(root), "--cohort-file", str(root / "data" / "cohorts" / "dices350_cohorts.json"),
                                       "--evidence", str(root / "results" / "dices_validation" / "dices350_validation_evidence.json"),
                                       "--out-dir", folder])
        rebuilt = Path(folder) / DICES_SPLIT.name
        if code != 0 or not rebuilt.is_file() or rebuilt.read_bytes() != (root / DICES_SPLIT).read_bytes():
            raise SplitMismatchError(f"the DICES-350 split rerun does not match {DICES_SPLIT.as_posix()}")
    code = verify_study_generation.main(["--generator", "split", "--dataset-id", "measuring_hate_speech",
                                         "--plan-version", "split-v1", "--root", str(root)])
    if code != 0:
        raise SplitMismatchError(f"the Measuring Hate Speech split rerun did not match (exit {code})")
    return append_evaluation_line(root, SPLIT_STEP, [root / DICES_SPLIT, *(root / p for p in MHS_SPLIT_FILES)])


# ---------------------------------------------------------------- run


def outcomes(root: Path, dataset: str) -> tuple[dict[str, WorkerOutcome], RealData]:
    """Every worker of the dataset (group ``all``): Logical_Task count and the status of each applicable Detector."""
    plan, _ = read_plan(root / PLAN_PATH)
    definitions = as_definitions(read_rules(root / RULES_PATH))
    data = LOADERS[dataset](root, group="all")
    if "timing" in data.views:
        frozen = json.loads((root / str(T3_REFERENCE).format(dataset=dataset)).read_text(encoding="utf-8"))
        with_t3_references(data, frozen["medians_ms"])
    statuses: dict[str, dict[str, str]] = {}
    tasks: dict[str, int] = {}
    for definition in (d for d in DEFINITION_IDS if d in APPLICABLE[dataset]):
        view = data.views[view_for(definition)]
        for worker in sorted(view):
            statuses.setdefault(worker, {})[definition] = detect(definition, worker, view[worker], definitions, plan.common).status
            tasks[worker] = max(tasks.get(worker, 0), len(view[worker].tasks))
    return {w: WorkerOutcome(tasks[w], statuses[w]) for w in sorted(statuses)}, data


def run(root: Path) -> list[Path]:
    check_evaluation_step(root)
    steps = [entry["step"] for entry in read_evaluation_record(root)]
    if SPLIT_STEP not in steps:
        raise StepOrderError("run verify-splits first: the split verification reruns are not recorded")
    if FAIRNESS_STEP in steps or any((root / RESULTS).glob("*")):
        raise StepOrderError("the fairness check runs once: a result or its Evaluation_Record line already exists")
    # The Eligible_Worker minimum of Logical_Tasks (R6.8), as the Rules_File states it.
    minimum_tasks = read_rules(root / RULES_PATH).min_logical_tasks
    prepared: list[tuple[str, list[dict[str, object]], dict[str, object]]] = []
    for dataset in DATASETS:
        attributes, problems = read_attributes(root, dataset)
        check_attributes(dataset, problems, root / PRIVATE)
        worker_outcomes, data = outcomes(root, dataset)
        check_worker_sets(dataset, attributes, worker_outcomes, root / PRIVATE)
        detectors = [d for d in DEFINITION_IDS if d in APPLICABLE[dataset]]
        if dataset == "dices350":
            assert data.cohort_of is not None
            cohorts = {"retained_104": {w: o for w, o in worker_outcomes.items() if data.cohort_of.get(w) == "retained_104"},
                       "all_123": worker_outcomes}
        else:
            cohorts = {"all": worker_outcomes}
        rows: list[dict[str, object]] = []
        keys: dict[str, object] = {}
        for cohort, members in cohorts.items():
            cohort_rows, cohort_keys = fairness_rows(dataset, cohort, members, attributes, ATTRIBUTES[dataset], detectors, minimum_tasks)
            rows += cohort_rows
            keys[cohort] = cohort_keys
        prepared.append((dataset, rows, keys))
    written = [write_outputs(root, dataset, rows, keys)[0] for dataset, rows, keys in prepared]
    append_evaluation_line(root, FAIRNESS_STEP, written)
    return written


# ---------------------------------------------------------------- command line


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The Stage 5 fairness check (research only), after the freeze.")
    parser.add_argument("step", choices=["verify-splits", "run"])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        if args.step == "verify-splits":
            verify_splits(args.root)
            print(f"OK split verification reruns match; recorded as {SPLIT_STEP!r}")
        else:
            for path in run(args.root):
                print(f"OK {path.relative_to(args.root).as_posix()}")
    except (FreezeError, StepOrderError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_REFUSED
    except SplitMismatchError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_MISMATCH
    except (FairnessError, DataCheckError, RulesError, PlanError, OSError, ValueError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_FAILED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
