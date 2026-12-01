"""Write the Stage 5 Freeze_Record once (pattern-analysis task 5.11; design section 5).

The owner runs it after reviewing the development results. It writes
``data/pattern_analysis/freeze_record.json`` with the SHA-256 of every item of design section 5: the code
items and data items named below, and every first-party module the code items import (``patterns.freeze``
adds those). The research-only attribute files are named here only so that their bytes are hashed; no
value in them is read. The script refuses
when the record already exists, when any evaluation output or the Evaluation_Record exists, or when a
required item is missing (each one is named).

``--verify`` writes nothing: it recomputes every frozen item and every Evaluation_Record line and names each
changed, missing or added item.

Exit codes: 0 written, or verified unchanged; 2 a bad argument; 3 refused (the message names the reason
and each item).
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

from annotation_autopsy.patterns.freeze import (  # noqa: E402
    FREEZE_RECORD,
    FreezeError,
    check_evaluation_step,
    create_freeze_record,
    read_freeze_record,
)

EXIT_OK, EXIT_FAILED, EXIT_REFUSED = 0, 2, 3

CODE_FILES: tuple[str, ...] = (
    "src/annotation_autopsy/research/fairness_check.py",
    "scripts/simulate_workers.py",
    "scripts/detect_patterns.py",
    "scripts/evaluate_patterns.py",
    "scripts/freeze_patterns.py",
    "scripts/fairness_check.py",
)
SPLIT_DATASETS: tuple[str, ...] = ("judgmentbench", "goemotions", "measuring_hate_speech", "crowdspeech")
REAL_DATASETS: tuple[str, ...] = ("dices350", *SPLIT_DATASETS, "privacyalign")
DATA_FILES: tuple[str, ...] = (
    "requirements-lock.txt",
    ".kiro/specs/study-datasets-collection/simulation_plan_v1_parameters.md",
    "data/simulated/plans/simulation_plan_v1.json",
    "data/pattern_analysis/rules_v1.json",
    "data/cohorts/dices350_cohorts.json",
    "data/cohorts/dices350_worker_split.json",
    "data/cohorts/dices350_split_generation_record.json",
    # Input of the DICES-350 split verification rerun (the recorded cohort file hash).
    "results/dices_validation/dices350_validation_evidence.json",
    *(f"data/processed/{d}/split-v1/worker_split.json" for d in SPLIT_DATASETS),
    *(f"data/study_datasets/{d}/plans/split-v1/hash_record.json" for d in SPLIT_DATASETS),
    # Real source files of design section 4.
    "data/processed/dices350_operational.csv",
    "data/processed/judgmentbench/shared_table.csv",
    "data/processed/judgmentbench/linked_human_rubric.csv",
    "data/processed/judgmentbench/linked_human_comparative.csv",
    "data/processed/goemotions/shared_table.csv",
    "data/processed/goemotions/linked_emotion_labels.csv",
    "data/processed/measuring_hate_speech/shared_table.csv",
    "data/processed/measuring_hate_speech/linked_ordinal_labels.csv",
    "data/processed/crowdspeech/shared_table.csv",
    # Research-only attribute files of design section 6: bytes hashed only, read only by the fairness check.
    "data/processed/dices350_demographics_research_only.csv",
    "data/processed/measuring_hate_speech/measuring_hate_speech_attributes_research_only.csv",
    "experiments/fairness_check/protocol.md",
    # T3 references, the Applicability_Record and the development outputs.
    "data/pattern_analysis/t3_reference_dices350.json",
    "data/pattern_analysis/t3_reference_judgmentbench.json",
    "results/pattern_analysis/applicability.json",
    "results/pattern_analysis/simulated_development.json",
    *(f"results/pattern_analysis/real_{d}.json" for d in REAL_DATASETS),
    *(f"data/simulated/generated/development/{name}" for name in (
        "records.csv", "ground_truth.csv", "activity_events.csv", "activity_capture_status.csv")),
)
REQUIRED: tuple[str, ...] = (*CODE_FILES, *DATA_FILES)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write the Stage 5 Freeze_Record once, or verify it.")
    parser.add_argument("--verify", action="store_true", help="check the frozen state and write nothing")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="repository root (default: the real one)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        if args.verify:
            check_evaluation_step(args.root)
            print(f"OK {FREEZE_RECORD.as_posix()}: {len(read_freeze_record(args.root))} frozen items unchanged")
        else:
            path = create_freeze_record(args.root, REQUIRED)
            print(f"OK {path.relative_to(args.root).as_posix()}: {len(read_freeze_record(args.root))} frozen items")
    except FreezeError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_REFUSED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
