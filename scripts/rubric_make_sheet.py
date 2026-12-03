"""Build the Stage 8B Answer_Sheet and Commitment_Record, or run the release check (rubric-evaluation task 6).

Modes
-----
``build``   Reads the Guideline (checked against ``plan_v1.json``) and ``items_v1.json``, writes the
            blank ``answer_sheet_r1.html``, generates the Nonce in the private folder if none exists,
            and writes ``commitment_r1.json``. Refuses when a Commitment_Record already exists.
``verify``  The release check of Requirement 4.3: the Guideline, the plan file's Guideline hash, the
            Items_File and the blank Answer_Sheet against their digests, and every one of these files
            and the Commitment_Record committed and unchanged. Prints pass or each problem.

``--private-folder DIR`` is required: the folder outside the repository that holds the Design_Key
(``rubric_design_key_v1.json``) and the Nonce (``rubric_design_key_nonce_v1.txt``). The script prints
file names, digests and pass/fail only, never Item text or Design_Key content.

Exit codes: 0 ok; 2 a missing or invalid input; 3 a refused build or a failed release check.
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

from annotation_autopsy.ingest.fileio import write_bytes_atomic  # noqa: E402
from annotation_autopsy.rubric_eval.commitment import (  # noqa: E402
    CommitmentError,
    StudyPaths,
    build_commitment,
    git_committed,
    release_problems,
    write_commitment,
)
from annotation_autopsy.rubric_eval.design_key import NonceError, generate_nonce  # noqa: E402
from annotation_autopsy.rubric_eval.guideline import GuidelineError, read_guideline, read_plan  # noqa: E402
from annotation_autopsy.rubric_eval.items import ItemsFile  # noqa: E402
from annotation_autopsy.rubric_eval.sheet import build_sheet  # noqa: E402

DATA = Path("data") / "rubric_eval"
KEY_NAME = "rubric_design_key_v1.json"
NONCE_NAME = "rubric_design_key_nonce_v1.txt"


def study_paths(root: Path, private: Path) -> StudyPaths:
    data = root / DATA
    return StudyPaths(guideline=data / "rubric_guideline_v1.md", plan=data / "plan_v1.json", items=data / "items_v1.json",
                      sheet=data / "answer_sheet_r1.html", record=data / "commitment_r1.json",
                      design_key=private / KEY_NAME, nonce=private / NONCE_NAME)


def _private_folder(root: Path, private: Path) -> str | None:
    resolved, repo = private.resolve(), root.resolve()
    if not private.is_dir():
        return f"private folder {private.name} does not exist"
    if resolved == repo or repo in resolved.parents:
        return "the private folder must be outside the repository"
    return None


def build(paths: StudyPaths, root: Path, private: Path) -> int:
    problem = _private_folder(root, private)
    if problem:
        print(f"REFUSED {problem}")
        return 2
    if paths.record.exists():
        print(f"REFUSED {paths.record.name} already exists; nothing is rebuilt")
        return 3
    if not paths.design_key.is_file():
        print(f"REFUSED {KEY_NAME} is missing from the private folder")
        return 2
    try:
        guideline = read_guideline(paths.guideline, read_plan(paths.plan).guideline_sha256)
        items = ItemsFile.model_validate_json(paths.items.read_bytes(), strict=True)
    except (OSError, ValueError, GuidelineError) as error:
        print(f"INVALID {type(error).__name__}: {str(error).splitlines()[0]}")
        return 2
    write_bytes_atomic(paths.sheet, build_sheet(guideline, items).encode("utf-8"))
    try:
        if not paths.nonce.exists():
            generate_nonce(paths.nonce, paths.record)
        record = build_commitment(paths)
        write_commitment(paths, record)
    except (NonceError, CommitmentError) as error:
        print(f"REFUSED {error}")
        return 3
    print(f"OK wrote {paths.sheet.name} sha256 {record.answer_sheet_sha256}")
    print(f"OK wrote {paths.record.name}: items {record.items_sha256}, guideline {record.guideline_sha256}, key commitment {record.key_commitment}")
    return 0


def verify(paths: StudyPaths, root: Path) -> int:
    try:
        problems = release_problems(paths, git_committed(root))
    except (CommitmentError, OSError, ValueError) as error:
        print(f"INVALID {type(error).__name__}: {str(error).splitlines()[0]}")
        return 2
    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        return 3
    print("PASS release check: every digest matches and every file is committed and unchanged")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("build", "verify"))
    parser.add_argument("--private-folder", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    paths = study_paths(args.root, args.private_folder)
    return build(paths, args.root, args.private_folder) if args.mode == "build" else verify(paths, args.root)


if __name__ == "__main__":
    sys.exit(main())
