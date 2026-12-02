"""``make_reserves.py``: split every conversation of the Operational_Table into the dev and held-out reserves (Req 29).

Runs the ``table`` integrity level first, then writes ``conversation_reserves.json``: the seed, the algorithm, both
counts, the SHA-256 of the table and of its conversation-id list, and the two id lists. It prints only the counts.
Exit codes: 0 written, 2 usage or input error.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.benchmark.plan.reserves import FILE_NAME, build_reserves, reserve_bytes, source_ids
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="make_reserves.py", description="Split the conversations into the dev and held-out reserves.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--dev-count", type=int, required=True)
    cli.add_output_args(parser)
    return parser


def main(argv: Sequence[str] | None = None, root: Path | None = None, pins: integrity.Pins | None = None,
         expected: integrity.Expectations | None = None) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    pins = pins if pins is not None else integrity.Pins.production(base)
    expected = expected if expected is not None else integrity.Expectations.production(base)
    paths = integrity.InputPaths.under(base, pins)
    table = integrity.check_table(paths, pins, expected)
    ids = source_ids(table["conversation_id"])
    if not 0 < args.dev_count < len(ids):
        raise BenchmarkError(MsgId.RESERVE_PROBLEM, file=FileLabel(FILE_NAME), check=CheckName("reserve_count_out_of_range"))
    folder = OutputFolder.open(args)
    reserves = build_reserves(ids, args.seed, args.dev_count, sha256_file(paths.table))
    label = folder.write(LayoutName.fixed(FILE_NAME), reserve_bytes(reserves))
    reporter = Reporter()
    reporter.say(MsgId.RESERVE_COUNTS, file=label, dev=reserves.dev_count, heldout=reserves.heldout_count)
    reporter.say(MsgId.CHECK_PASSED, file=label)
    return EXIT_OK
