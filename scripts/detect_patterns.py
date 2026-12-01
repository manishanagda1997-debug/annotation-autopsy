"""Run the Stage 5 Detectors on a Development_Group (pattern-analysis task 5.9).

``--simulated development`` reads ``data/simulated/generated/development/`` (records, activity events and
capture status for the Detectors; the ground truth only afterwards, for the block report) and writes
``results/pattern_analysis/simulated_development.json`` (design section 5).

``--real <dataset> --group development`` runs the data check and the applicable Detectors on the
Development_Group of a real dataset and writes the development section of
``results/pattern_analysis/real_<dataset>.json``.
For DICES-350 and JudgmentBench it also writes ``data/pattern_analysis/t3_reference_<dataset>.json`` (task
keys and medians only). Every run rewrites ``results/pattern_analysis/applicability.json``.

No output holds a worker ID. Before the freeze only the development group exists here. Once the
Freeze_Record exists the development outputs are frozen, so the script refuses to rewrite them.

Exit codes: 0 written; 2 an input or the rules are invalid, or the data check stopped (the message names
the file and column); 3 the Freeze_Record exists.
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

from annotation_autopsy.patterns.detectors import detect, detect_all, read_simulated_workers  # noqa: E402
from annotation_autopsy.patterns.evaluate import REAL_NOTE, SIMULATED_NOTE, block_report, read_blocks, real_counts  # noqa: E402
from annotation_autopsy.patterns.real_data import (  # noqa: E402
    APPLICABLE,
    DATASETS,
    LOADERS,
    PRIVACYALIGN_REASON,
    DataCheckError,
    applicability,
    t3_reference_table,
    view_for,
    with_t3_references,
)
from annotation_autopsy.patterns.freeze import FREEZE_RECORD  # noqa: E402
from annotation_autopsy.patterns.rules import RULES_PATH, RulesError, as_definitions, read_rules  # noqa: E402
from annotation_autopsy.simulation.patterns import DEFINITION_IDS  # noqa: E402
from annotation_autopsy.simulation.plan import PLAN_PATH, PlanError, canonical_json, read_plan  # noqa: E402

RESULTS = Path("results") / "pattern_analysis"
DATA = Path("data") / "pattern_analysis"
EXIT_OK, EXIT_FAILED, EXIT_FROZEN = 0, 2, 3


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json(value).encode("utf-8"))


def run_simulated(root: Path) -> Path:
    plan, _ = read_plan(root / PLAN_PATH)
    definitions = as_definitions(read_rules(root / RULES_PATH))
    folder = root / "data" / "simulated" / "generated" / "development"
    results = detect_all(read_simulated_workers(folder), definitions, plan.common)
    report = {"group": "development", "rules_version": "rules-v1", "note": SIMULATED_NOTE,
              "detectors": block_report(results, read_blocks(folder), plan.common.signals)}
    out = root / RESULTS / "simulated_development.json"
    _write(out, report)
    return out


def run_real(root: Path, dataset: str) -> list[Path]:
    plan, _ = read_plan(root / PLAN_PATH)
    definitions = as_definitions(read_rules(root / RULES_PATH))
    written = [root / RESULTS / "applicability.json"]
    _write(written[0], applicability())
    if dataset == "privacyalign":
        out = root / RESULTS / "real_privacyalign.json"
        _write(out, {"dataset_id": dataset, "development": {"status": PRIVACYALIGN_REASON}})
        return [*written, out]
    data = LOADERS[dataset](root)
    if "timing" in data.views:
        references = t3_reference_table(data)
        with_t3_references(data, references)
        reference_file = root / DATA / f"t3_reference_{dataset}.json"
        _write(reference_file, {"dataset_id": dataset, "group": "development", "minimum_durations": 3, "medians_ms": references})
        written.append(reference_file)
    which = [d for d in DEFINITION_IDS if d in APPLICABLE[dataset]]
    results = [
        detect(definition, worker, data.views[view_for(definition)][worker], definitions, plan.common)
        for definition in which for worker in sorted(data.views[view_for(definition)])
    ]
    out = root / RESULTS / f"real_{dataset}.json"
    _write(out, {"dataset_id": dataset, "rules_version": "rules-v1", "note": REAL_NOTE,
                 "development": {"counts": real_counts(results, data.cohort_of)}})
    return [*written, out]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Stage 5 Detectors on a Development_Group.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulated", choices=["development"])
    mode.add_argument("--real", choices=DATASETS)
    parser.add_argument("--group", choices=["development"], default="development")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    if (args.root / FREEZE_RECORD).exists():
        print(f"ERROR {FREEZE_RECORD.as_posix()} exists: the development outputs are frozen and are not rewritten", file=sys.stderr)
        return EXIT_FROZEN
    try:
        paths = [run_simulated(args.root)] if args.simulated else run_real(args.root, args.real)
    except (DataCheckError, RulesError, PlanError, OSError, ValueError) as error:
        print("ERROR " + str(error).replace(args.root.resolve().as_posix() + "/", ""), file=sys.stderr)
        return EXIT_FAILED
    for path in paths:
        print(f"OK {path.relative_to(args.root).as_posix()}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
