"""Generate the Task_Sample of one study dataset (design C8, C9; Requirements 11 and 25; task 8.14).

A thin wrapper around ``ingest.study.generation.generate_task_sample``. It writes only the files this
generator owns, for one Sampling_Plan version: ``task_sample.json``, ``final_comparison_sample.json``
when the plan enables it, and the Sample_Generation_Record. It never touches a worker file or a split file.
It reads no network, no research-only file and no model table.

Command line
------------
``--dataset-id ID``            required
``--plan-version VERSION``     required, for example ``sampling-v1``
``--root DIR``                 repository root (default: the real one); output goes below it
There is no option for an author-reported test count. The count comes only from the Dataset_Record
figures with id ``test_item_count`` (``resolve_figures``), each with its Author_Source, unit, version and
definition status. The Final_Comparison_Sample always holds every item of the plan's final splits, in source
order. The figures are compared with the generated count and reported; they never add, remove or change items.

- one figure: the generated count is compared with it, and the result is printed and written;
- no figure: the run prints that no author-reported test count is available and does not fail;
- several figures: none is chosen. The generated count is compared with each one, every comparison is
  printed and written with its Author_Source, and none is dropped (R10.6).

The comparisons are in ``final_comparison_sample.json`` under ``author_count_comparisons``.

Exit codes: 0 written; 2 an input is missing or invalid; 3 refused (uncommitted change in a guarded path,
an owned path already exists, a split leak, git cannot run).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.identity import GitRunner, make_git_runner, utc_now  # noqa: E402
from annotation_autopsy.ingest.study.generation import (  # noqa: E402
    EXIT_INPUT,
    EXIT_OK,
    classify_failure,
    generate_task_sample,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sample_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--plan-version", required=True)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def main(
    argv: Sequence[str] | None = None,
    git: GitRunner | None = None,
    now: Callable[[], datetime] = utc_now,
) -> int:
    """Run the script and return the exit code."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INPUT
    try:
        layout = StudyPaths(args.root)
        runner = git if git is not None else make_git_runner(args.root)
        outcome = generate_task_sample(layout, args.dataset_id, args.plan_version, runner, now)
    except Exception as exc:  # every failure becomes an exit code and one line
        code, message = classify_failure(exc)
        print(f"ERROR {message}", file=sys.stderr)
        return code
    for path in (*outcome.result.data_paths, outcome.result.record_path):
        print(f"OK {path.relative_to(args.root).as_posix()}")
    for note in outcome.notes:
        print(note)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
