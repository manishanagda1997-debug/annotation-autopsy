"""Build the DICES worker split (Requirement 16).

Reads rater IDs from data/cohorts/dices350_cohorts.json only, checks its SHA-256 against the
committed DICES evidence report, and writes dices350_worker_split.json and
dices350_split_generation_record.json directly in data/cohorts/. The cohort file is never
modified. Exit codes: 0 ok, 2 refused.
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

from annotation_autopsy.ingest.identity import GitRunner, make_git_runner  # noqa: E402
from annotation_autopsy.reference.dices_split import DicesSplitError, generate_dices_split  # noqa: E402

DEFAULT_SEED: int = 20261121  # owner-approved in task 8.11
COHORT_FILE = REPO_ROOT / "data" / "cohorts" / "dices350_cohorts.json"
EVIDENCE_FILE = REPO_ROOT / "results" / "dices_validation" / "dices350_validation_evidence.json"
OUT_DIR = REPO_ROOT / "data" / "cohorts"


def main(argv: Sequence[str] | None = None, git: GitRunner | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the DICES worker split.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--cohort-file", type=Path, default=COHORT_FILE)
    parser.add_argument("--evidence", type=Path, default=EVIDENCE_FILE)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args(argv)
    runner = git if git is not None else make_git_runner(args.repo_root)
    try:
        outcome = generate_dices_split(
            args.repo_root, args.cohort_file, args.evidence, args.out_dir, args.seed, runner
        )
    except DicesSplitError as exc:
        print(f"ERROR {exc}", file=sys.stderr)
        return 2
    state = "written" if outcome.written else "unchanged (same bytes)"
    print(f"OK DICES worker split {state}: {outcome.split_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
