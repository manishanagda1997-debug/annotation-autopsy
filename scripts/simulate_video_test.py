"""Generate the simulated video-viewing timing test groups (study task 26.3; Requirement 19).

A thin wrapper around ``simulation.video``. It reads only the committed plan file
``data/simulated/plans/video_test_plan_v1.json``, uses numbers only, makes no AI call, reads no real
dataset and opens no video file. Output goes only to
``data/simulated/generated/video_test/<group>/`` below ``--root``: ``records.csv`` and ``ground_truth.csv``.

Command line
------------
``--group NAME``   ``development`` or ``evaluation`` (repeatable; default both)
``--root DIR``     repository root (default: the real one)

Exit codes: 0 written; 2 the plan is missing or invalid, a group is unknown, or writing failed.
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

from annotation_autopsy.simulation.video import (  # noqa: E402
    GROUPS,
    PLAN_PATH,
    VideoPlanError,
    generate_group,
    read_plan,
    write_group,
)

EXIT_OK = 0
EXIT_FAILED = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate the simulated video-viewing timing test groups.")
    parser.add_argument("--group", action="append", choices=GROUPS)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def run(root: Path, groups: Sequence[str]) -> list[str]:
    """Generate and write each group; returns the printed lines."""
    plan, _ = read_plan(root / PLAN_PATH)
    lines: list[str] = []
    for group in groups:
        generated = generate_group(plan, group)
        folder = write_group(plan, generated, root)
        lines.append(f"OK {group}: {len(generated.workers)} simulated workers in {folder.relative_to(root).as_posix()}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        lines = run(args.root, args.group or list(GROUPS))
    except (VideoPlanError, OSError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_FAILED
    print("\n".join(lines))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
