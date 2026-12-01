"""The Stage 5 evaluation steps, run once each after the freeze (pattern-analysis task 5.12; design section 5).

Every step first runs ``patterns.freeze.check_evaluation_step``: it refuses, naming each item, when a frozen
item changed, went missing or was added, or when an earlier Evaluation_Record line no longer holds. Every
step appends exactly one Evaluation_Record line with the SHA-256 of what it wrote, and is refused once that
line exists. No step changes the Freeze_Record.

``predict``          first regenerates the simulated Evaluation_Group from the frozen plan in an OS temporary
                     folder and compares all four files byte for byte with ``data/simulated/generated/evaluation/``
                     (made by ``simulate_workers.py --group evaluation``); any difference is named and refused, so
                     the inputs and the ground truth are the simulator's own output when prediction begins. Then
                     the Detectors read records, activity events and capture status only. Writes
                     ``data/pattern_analysis/predictions_evaluation.csv`` and records it together with the four
                     generated files, so none of them can change before the join. The ground truth is compared as
                     bytes, never parsed, on the detection path.
``join``             refused until the ``predict`` line exists. Reads the predictions file as written (its SHA-256
                     is checked first), then the ground truth, and writes the block report to
                     ``results/pattern_analysis/simulated_evaluation.json``.
``real DATASET``     refused until the ``join`` line exists. The applicable Detectors on the Evaluation_Group of one
                     real dataset, with the frozen T3
                     references. Writes ``results/pattern_analysis/real_<dataset>_evaluation.json`` (decision P11).
                     PrivacyAlign has no worker-level analysis (R6.2), so it is not a choice.

No output holds a worker ID except the predictions file, which stays with the simulated workers it describes.

Exit codes: 0 done; 2 an input is missing or invalid; 3 refused (the frozen state does not hold, a step is out
of order or already ran, or the generated Evaluation_Group is not the simulator's output).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.patterns.detectors import detect, detect_all, read_simulated_workers, write_predictions  # noqa: E402
from annotation_autopsy.patterns.evaluate import (  # noqa: E402
    EVALUATION_FOLDER,
    PREDICT_STEP,
    PREDICTIONS,
    REAL_NOTE,
    SIMULATED_NOTE,
    block_report,
    read_evaluation_blocks,
    read_predictions,
    real_counts,
)
from annotation_autopsy.patterns.freeze import FreezeError, append_evaluation_line, check_evaluation_step, read_evaluation_record  # noqa: E402
from annotation_autopsy.patterns.real_data import APPLICABLE, LOADERS, DataCheckError, view_for, with_t3_references  # noqa: E402
from annotation_autopsy.patterns.rules import RULES_PATH, RulesError, as_definitions, read_rules  # noqa: E402
from annotation_autopsy.simulation.generate import generate_group, group_bytes  # noqa: E402
from annotation_autopsy.simulation.patterns import DEFINITION_IDS  # noqa: E402
from annotation_autopsy.simulation.plan import PLAN_PATH, PlanError, canonical_json, read_plan  # noqa: E402

EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 2, 3
JOIN_STEP = "join"
REAL_DATASETS: tuple[str, ...] = ("dices350", "judgmentbench", "goemotions", "measuring_hate_speech", "crowdspeech")
GENERATED_FILES: tuple[str, ...] = ("records.csv", "activity_events.csv", "activity_capture_status.csv", "ground_truth.csv")
RESULTS = Path("results") / "pattern_analysis"
T3_REFERENCE = "data/pattern_analysis/t3_reference_{dataset}.json"


class StepOrderError(ValueError):
    """A step ran out of order or ran before."""


class EvaluationInputError(ValueError):
    """The generated Evaluation_Group on disk is not the simulator's output for the frozen plan."""


_REGENERATED: dict[str, dict[str, bytes]] = {}


def regenerated_evaluation_group(root: Path) -> dict[str, bytes]:
    """The four Evaluation_Group files the frozen plan produces, made outside the repository (cached per plan bytes)."""
    plan_bytes = (root / PLAN_PATH).read_bytes()
    key = hashlib.sha256(plan_bytes).hexdigest()
    if key not in _REGENERATED:
        plan, _ = read_plan(root / PLAN_PATH)
        _REGENERATED[key] = group_bytes(plan, generate_group(plan, "evaluation"))
    return _REGENERATED[key]


def check_generated_group(root: Path) -> None:
    """Refuse unless every generated Evaluation_Group file equals the simulator's output, naming each that differs."""
    folder = root / EVALUATION_FOLDER
    expected = regenerated_evaluation_group(root)
    missing = [name for name in GENERATED_FILES if not (folder / name).is_file()]
    if missing:
        raise StepOrderError(f"the simulated Evaluation_Group is not generated (missing {', '.join(missing)}); run simulate_workers.py --group evaluation")
    differ = [name for name in GENERATED_FILES if (folder / name).read_bytes() != expected[name]]
    extra = sorted(p.name for p in folder.iterdir() if p.name not in GENERATED_FILES)
    if differ or extra:
        raise EvaluationInputError("the generated Evaluation_Group differs from the simulator's output for the frozen plan: "
                                   + ", ".join([*(f"changed: {EVALUATION_FOLDER.as_posix()}/{n}" for n in differ),
                                                *(f"extra file: {EVALUATION_FOLDER.as_posix()}/{n}" for n in extra)]))


def _start(root: Path, step: str, needs: str | None = None) -> None:
    check_evaluation_step(root)
    steps = [entry["step"] for entry in read_evaluation_record(root)]
    if step in steps:
        raise StepOrderError(f"the evaluation step {step!r} already ran; each step runs once")
    if needs is not None and needs not in steps:
        raise StepOrderError(f"run {needs!r} first: the step {step!r} needs its Evaluation_Record line")


def _write(path: Path, value: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(value).encode("utf-8"))
    return path


def predict(root: Path) -> Path:
    _start(root, PREDICT_STEP)
    folder = root / EVALUATION_FOLDER
    check_generated_group(root)
    plan, _ = read_plan(root / PLAN_PATH)
    definitions = as_definitions(read_rules(root / RULES_PATH))
    out = root / PREDICTIONS
    out.parent.mkdir(parents=True, exist_ok=True)
    write_predictions(out, detect_all(read_simulated_workers(folder), definitions, plan.common))
    append_evaluation_line(root, PREDICT_STEP, [out, *(folder / name for name in GENERATED_FILES)])
    return out


def join(root: Path) -> Path:
    _start(root, JOIN_STEP, needs=PREDICT_STEP)
    plan, _ = read_plan(root / PLAN_PATH)
    results = read_predictions(root / PREDICTIONS)
    report = {"group": "evaluation", "rules_version": "rules-v1", "note": SIMULATED_NOTE,
              "detectors": block_report(results, read_evaluation_blocks(root), plan.common.signals)}
    out = _write(root / RESULTS / "simulated_evaluation.json", report)
    append_evaluation_line(root, JOIN_STEP, [out])
    return out


def real(root: Path, dataset: str) -> Path:
    step = f"real_{dataset}"
    _start(root, step, needs=JOIN_STEP)
    plan, _ = read_plan(root / PLAN_PATH)
    definitions = as_definitions(read_rules(root / RULES_PATH))
    data = LOADERS[dataset](root, group="evaluation")
    if "timing" in data.views:
        frozen = json.loads((root / T3_REFERENCE.format(dataset=dataset)).read_text(encoding="utf-8"))
        with_t3_references(data, frozen["medians_ms"])
    results = [
        detect(definition, worker, data.views[view_for(definition)][worker], definitions, plan.common)
        for definition in DEFINITION_IDS if definition in APPLICABLE[dataset]
        for worker in sorted(data.views[view_for(definition)])
    ]
    out = _write(root / RESULTS / f"real_{dataset}_evaluation.json",
                 {"dataset_id": dataset, "rules_version": "rules-v1", "note": REAL_NOTE,
                  "evaluation": {"counts": real_counts(results, data.cohort_of)}})
    append_evaluation_line(root, step, [out])
    return out


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The Stage 5 evaluation steps, each run once after the freeze.")
    parser.add_argument("step", choices=["predict", "join", "real"])
    parser.add_argument("dataset", nargs="?", choices=REAL_DATASETS)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        if (args.step == "real") != (args.dataset is not None):
            _parser().error("a dataset is given with the real step, and only with it")
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        if args.step == "predict":
            out = predict(args.root)
        elif args.step == "join":
            out = join(args.root)
        else:
            out = real(args.root, args.dataset)
    except (FreezeError, StepOrderError, EvaluationInputError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_REFUSED
    except (DataCheckError, RulesError, PlanError, OSError, ValueError) as error:
        print("ERROR " + str(error).replace(args.root.resolve().as_posix() + "/", ""), file=sys.stderr)
        return EXIT_FAILED
    print(f"OK {out.relative_to(args.root).as_posix()}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
