"""Generate the Dataset_Worker_Split_File of one study dataset (design C10; Requirement 20; task 8.14).

A thin wrapper around ``ingest.study.generation.generate_worker_split``. The route comes from the
Dataset_Record. Hash_Only (default): the split file goes to ``data/processed/<id>/<split_version>/`` and
the Hash_Record to the Plan_Version_Folder. Committed_ID_Route: the split file goes to
``data/cohorts/<id>/<split_version>/`` with a Split_Generation_Record. The splitter first checks the
Worker_Count_File against the SHA-256 stored in its record. It writes only its own files.

``dices350`` is refused (exit 3) before anything is read: its split is built only by ``build_dices_split.py``.
A group-level dataset prints "Group_Level_Dataset: <statement>" and writes nothing (exit 0).

Command line
------------
``--dataset-id ID``            required
``--plan-version VERSION``     required, for example ``split-v1``
``--root DIR``                 repository root (default: the real one); output goes below it

Exit codes: 0 written, or a group-level dataset (nothing written); 2 an input is missing or invalid;
3 refused (dices350, an unmet condition of R20.2, a results file under experiments/, uncommitted change in a
guarded path, an owned path already exists, git cannot run); 4 the Worker_Count_File is missing, changed, or
has no stored SHA-256.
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
    generate_worker_split,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.splitting import GroupLevelDatasetRefused  # noqa: E402


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="split_study.py", description=__doc__.split("\n")[0], allow_abbrev=False)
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
        outcome = generate_worker_split(layout, args.dataset_id, args.plan_version, runner, now)
    except (GroupLevelStop, GroupLevelDatasetRefused) as stop:
        text = str(stop)
        print(text if text.startswith("Group_Level_Dataset") else f"Group_Level_Dataset: {text}")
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
