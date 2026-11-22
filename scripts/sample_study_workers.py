"""Generate the Worker_Sample and Worker_Count_File of one study dataset (design C8, C9; Requirement 12; task 8.14).

A thin wrapper around ``ingest.study.generation.generate_worker_files``. The route comes from the
Dataset_Record. Hash_Only (default): both files go to ``data/processed/<id>/<plan_version>/`` and the
Hash_Record to the Plan_Version_Folder. Committed_ID_Route: both files go to
``data/samples/<id>/<plan_version>/`` with a Split_Generation_Record. It writes only these files and
never touches a Task_Sample or a split file.

A dataset with no usable individual worker ID prints the statement
"No usable individual worker IDs are available in the collected source files." and writes nothing (exit 0).

Command line
------------
``--dataset-id ID``            required
``--plan-version VERSION``     required, for example ``sampling-v1``
``--root DIR``                 repository root (default: the real one); output goes below it

Exit codes: 0 written, or a group-level dataset (nothing written); 2 an input is missing or invalid;
3 refused (uncommitted change in a guarded path, an owned path already exists, git cannot run).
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
    GroupLevelStop,
    classify_failure,
    generate_worker_files,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sample_study_workers.py", description=__doc__.split("\n")[0], allow_abbrev=False)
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
        outcome = generate_worker_files(layout, args.dataset_id, args.plan_version, runner, now)
    except GroupLevelStop as stop:
        print(str(stop))
        return EXIT_OK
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
