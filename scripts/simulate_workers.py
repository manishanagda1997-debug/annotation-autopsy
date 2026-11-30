"""Generate the simulated worker groups of Simulation_Plan v1 (study task 24.8, built in Stage 5 task 5.6).

Its ``--representative`` run is Stage 5 task 5.7.

A thin wrapper around ``simulation.generate.generate_group``. It reads only the committed plan file,
makes no AI call and reads no real dataset. Output goes only to
``data/simulated/generated/<group>/`` below ``--root``: ``records.csv``, ``ground_truth.csv``,
``activity_events.csv`` and ``activity_capture_status.csv``. The retry table of plan section 16.2 is
always printed.

The evaluation group is generated only after the Stage 5 freeze (pattern-analysis decision P4): the script
refuses ``--group evaluation`` (before anything is generated or written) until
``data/pattern_analysis/freeze_record.json`` exists below ``--root``, so no evaluation record can exist
while rules can still change. ``write_group`` applies the same check, so every write path respects it.
Until Stage 5 task 5.11 builds the Freeze_Record checks, the gate is the record's presence; 5.11 replaces
it with those checks.

Command line
------------
``--group NAME``       ``development`` or ``evaluation`` (repeatable; default ``development``)
``--representative``   one worker of every block, with the generation time, peak memory and output
                       size, and the full-run estimate scaled from it (plan section 27); before the
                       freeze this measures the development group only
``--root DIR``         repository root (default: the real one)

Exit codes: 0 written; 2 the plan is missing or invalid, or generation failed; 3 the evaluation group was
requested before the freeze.
"""

from __future__ import annotations

import argparse
import sys
import time
import tracemalloc
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.simulation.context import GenerationError  # noqa: E402
from annotation_autopsy.simulation.generate import (  # noqa: E402
    BeforeFreezeError,
    check_evaluation_allowed,
    generate_group,
    ground_truth_rows,
    render_retry_table,
    write_group,
)
from annotation_autopsy.simulation.plan import GROUPS, PLAN_PATH, PlanError, read_plan  # noqa: E402

EXIT_OK = 0
EXIT_FAILED = 2
EXIT_BEFORE_FREEZE = 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate the simulated worker groups.")
    parser.add_argument("--group", action="append", choices=GROUPS)
    parser.add_argument("--representative", action="store_true")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def _folder_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.iterdir() if p.is_file())


def run(root: Path, groups: Sequence[str], representative: bool) -> list[str]:
    """Generate and write each group; returns the printed lines. Every group is checked before any is generated."""
    for group in groups:
        check_evaluation_allowed(root, group)
    plan, _ = read_plan(root / PLAN_PATH)
    lines: list[str] = []
    total_workers = sum(block.workers for block in plan.common.roster)
    for group in groups:
        tracemalloc.start()
        started = time.perf_counter()
        generated = generate_group(plan, group, per_block=1 if representative else None)
        seconds = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        folder = write_group(plan, generated, root)
        size = _folder_bytes(folder)
        lines.append(f"OK {group}: {len(generated.workers)} simulated workers in {folder.relative_to(root).as_posix()}")
        lines.append(f"time {seconds:.1f} s, peak memory {peak / 1e6:.1f} MB, output {size / 1e6:.1f} MB")
        if representative:
            scale = total_workers / len(generated.workers)
            lines.append(f"full-run estimate: {seconds * scale:.0f} s, {size * scale / 1e6:.0f} MB for {total_workers} workers")
        lines.append(render_retry_table(plan, ground_truth_rows(generated, plan)).rstrip("\n"))
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_FAILED
    try:
        lines = run(args.root, args.group or ["development"], args.representative)
    except BeforeFreezeError as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_BEFORE_FREEZE
    except (PlanError, GenerationError, OSError) as error:
        print(f"ERROR {error}", file=sys.stderr)
        return EXIT_FAILED
    print("\n".join(lines))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
