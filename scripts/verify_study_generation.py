"""Verification rerun of one generated plan version of a study dataset (design C9; Requirement 12.26; task 8.16).

Regenerates the data files of one generator into a temporary folder outside the repository, compares each
byte for byte and by SHA-256 with the existing output file and with the SHA-256 in the existing generation
record, prints match or mismatch per file, and deletes the temporary folder. Nothing in the repository is
created, replaced or modified. The same generation guard as a normal run applies. Records are read from disk
as they are; git is not asked whether they are committed. For the splitter the Worker_Count_File check
(R20.29) runs first.

Command line
------------
``--generator NAME``           required: ``sample`` (task sample), ``workers`` (worker files) or ``split``
``--dataset-id ID``            required
``--plan-version VERSION``     required, for example ``sampling-v1`` or ``split-v1``
``--root DIR``                 repository root (default: the real one)

Before anything is regenerated, and before the temporary folder is made, the collected Raw_Files are
re-verified against the approved Pin_File with ``download.verify_raw`` (design step 2). ``load_checks.json``
is not consulted. Nothing is written on a failure.

Exit codes: 0 every file matches; 2 an input is missing or invalid, or a Raw_File is missing; 3 refused
(guard, git cannot run, Pin_File or licence gate, unsafe raw path); 4 verification failed, from one of three
causes that the message names: a Raw_File differs from the pin (size, SHA-256 or not a file; prefix
"Raw_Files do not match the Pin_File"), the Worker_Count_File is missing, changed or has no stored SHA-256
(prefix "Worker_Count_File"), or a regenerated file differs from the existing file or record (lines starting
"MISMATCH", naming the file, the expected SHA-256 and the observed SHA-256). A group-level dataset prints
its statement and exits 0.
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
    EXIT_VERIFICATION,
    GeneratorKind,
    GroupLevelStop,
    classify_failure,
    verify_generation,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.splitting import GroupLevelDatasetRefused  # noqa: E402
from annotation_autopsy.ingest.study.splitting_input import WorkerCountFileError  # noqa: E402

_KINDS: dict[str, GeneratorKind] = {"sample": "task_sample", "workers": "worker_file", "split": "splitter"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="verify_study_generation.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--generator", required=True, choices=sorted(_KINDS))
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
        results = verify_generation(_KINDS[args.generator], layout, runner, args.dataset_id, args.plan_version, now)
    except (GroupLevelStop, GroupLevelDatasetRefused) as stop:
        text = str(stop)
        print(text if text.startswith("Group_Level_Dataset") else f"Group_Level_Dataset: {text}")
        return EXIT_OK
    except Exception as exc:  # every failure becomes an exit code and one line
        code, message = classify_failure(exc)
        if isinstance(exc, WorkerCountFileError):
            message = f"Worker_Count_File problem: {message}"
        print(f"ERROR {message}", file=sys.stderr)
        return code
    failed = False
    for result in results:
        if result.matches:
            print(f"MATCH {result.path} sha256 {result.regenerated_sha256}")
        else:
            failed = True
            for problem in result.problems:
                print(f"MISMATCH {problem}", file=sys.stderr)
    return EXIT_VERIFICATION if failed else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
