"""Record the descriptive reason similarity of the simulated Evaluation_Group (simulation plan, section 8).

Usage: python scripts/reason_similarity.py

One evaluation step, step name ``reason_similarity``, run once after ``join``:

* it first runs ``patterns.freeze.check_evaluation_step``, which refuses, naming each item, when a frozen item
  changed, went missing or was added, or when an earlier Evaluation_Record line no longer holds;
* it is refused until the ``join`` line exists, once its own line exists, and while its result file exists;
* it checks that the four generated Evaluation_Group files equal the simulator's output for the frozen plan;
* it checks that the measure module and this script in the repository are the files that are running;
* it reads ``records.csv`` (the reasons) and ``ground_truth.csv`` (the pattern of each worker), writes
  ``results/pattern_analysis/reason_similarity.json``, and appends exactly one Evaluation_Record line holding the
  SHA-256 of the result, of the measure module and of this script.

The measure is descriptive only: no threshold, no verdict, and no Detector reads it. The Freeze_Record and the
earlier Evaluation_Record lines are never changed.

Exit codes: 0 done; 2 an input is missing or invalid; 3 refused.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from evaluate_patterns import JOIN_STEP, EvaluationInputError, StepOrderError, check_generated_group  # noqa: E402

from annotation_autopsy.patterns.evaluate import EVALUATION_FOLDER  # noqa: E402
from annotation_autopsy.patterns.freeze import (  # noqa: E402
    FreezeError,
    append_evaluation_line,
    check_evaluation_step,
    read_evaluation_record,
    sha256_file,
)
from annotation_autopsy.report import reason_similarity as measure  # noqa: E402
from annotation_autopsy.simulation.plan import PlanError, canonical_json  # noqa: E402

EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 2, 3
STEP = "reason_similarity"
OUTPUT = Path("results") / "pattern_analysis" / "reason_similarity.json"
MODULE = Path("src") / "annotation_autopsy" / "report" / "reason_similarity.py"
SCRIPT = Path("scripts") / "reason_similarity.py"
INPUTS: tuple[Path, ...] = (EVALUATION_FOLDER / "records.csv", EVALUATION_FOLDER / "ground_truth.csv")


def check_code(root: Path) -> None:
    """Refuse unless the recorded code files are byte for byte the files that are running."""
    running = {MODULE: Path(measure.__file__), SCRIPT: Path(__file__)}
    for name, path in running.items():
        stored = root / name
        if not stored.is_file() or stored.read_bytes() != path.read_bytes():
            raise StepOrderError(f"{name.as_posix()} in the repository is not the file that is running")


def run(root: Path) -> Path:
    check_evaluation_step(root)
    steps = [entry["step"] for entry in read_evaluation_record(root)]
    if STEP in steps:
        raise StepOrderError(f"the evaluation step {STEP!r} already ran; each step runs once")
    if JOIN_STEP not in steps:
        raise StepOrderError(f"run {JOIN_STEP!r} first: the step {STEP!r} needs its Evaluation_Record line")
    out = root / OUTPUT
    if out.exists():
        raise StepOrderError(f"{OUTPUT.as_posix()} already exists without its Evaluation_Record line")
    check_generated_group(root)
    check_code(root)
    folder = root / EVALUATION_FOLDER
    table = measure.summarise(measure.read_reasons(folder / "records.csv"), measure.read_patterns(folder / "ground_truth.csv"))
    inputs = [(p.as_posix(), sha256_file(root / p)) for p in INPUTS]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(canonical_json(measure.document("evaluation", table, inputs)).encode("utf-8"))
    append_evaluation_line(root, STEP, [out, root / MODULE, root / SCRIPT])
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        out = run(args.root)
    except (FreezeError, StepOrderError, EvaluationInputError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_REFUSED
    except (PlanError, OSError, ValueError, KeyError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_FAILED
    print(f"OK {out.relative_to(args.root).as_posix()}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
