"""``confirm_commitment.py``: record the owner's check that the pushed Commitment_Record is unchanged (Req 28.5, 28.6).

The owner checks with Git, outside the tools, then passes the round, the SHA-256 of the pushed record, the
40-character commit id and the owner's name. The confirmation is written only when ``commitment.confirm`` accepts
them against the record on disk; otherwise nothing is written, ``confirmation_mismatch`` is reported and the exit
status is 3. The script never runs Git.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.commitment import LockRefused, confirm, read_commitment_record, record_bytes
from annotation_autopsy.benchmark.tools import cli
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="confirm_commitment.py", description="Record the owner's confirmation of a pushed record.")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--pushed-record-sha256", required=True)
    parser.add_argument("--pushed-commit-id", required=True)
    parser.add_argument("--confirmed-by", required=True)
    cli.add_output_args(parser)
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def main(argv: Sequence[str] | None = None, now: Callable[[], datetime] = _utc_now) -> int:
    args = _parser().parse_args(argv)
    folder = OutputFolder.open(args)
    record_path = folder.path_of(LayoutName.for_round("commitment_record", max(args.round, 1)))
    try:
        record = read_commitment_record(record_path) if record_path.is_file() else None
        if record is None:
            raise LockRefused("confirmation_mismatch", record_path.name)
        confirmation = confirm(record_path, args.round, record.split, args.pushed_record_sha256, args.pushed_commit_id,
                               args.confirmed_by, now)
    except LockRefused as refusal:
        raise BenchmarkError(MsgId.COMMITMENT_REFUSED, reason=CheckName("confirmation_mismatch"), file=refusal.file) from None
    label = folder.write(LayoutName.for_round("commitment_confirmation", args.round), record_bytes(confirmation))
    Reporter().say(MsgId.CHECK_PASSED, file=label)
    return EXIT_OK
