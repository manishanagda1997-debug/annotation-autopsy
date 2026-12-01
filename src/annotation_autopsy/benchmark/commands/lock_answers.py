"""``lock_answers.py``: lock the labeller's answers of a round (Req 20, 28.7; design Mechanism 2).

Runs the commitment chain first (a refusal names the condition and the file role, exit 3). Then checks the
returned sheet ``labeller_answers.r<N>.csv`` in the output folder against ``case_input.json``: every case once,
a non-blank outcome among the four, known rule numbers; any problem lists the cases and writes nothing (exit 1).
An existing Lock_Record is never replaced: both hashes are reported (exit 3). The gold key is never opened, and the
two author files are read as bytes for hashing only.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.case.loader import CaseLoadError, load_cases
from annotation_autopsy.benchmark.commitment import CommitmentPaths, LockRefused, record_bytes, verify_commitment
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.lock import make_lock_record
from annotation_autopsy.benchmark.review.answers import parse_answers
from annotation_autopsy.benchmark.tools import cli
from annotation_autopsy.benchmark.tools.canonical import sha256_bytes, sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId, Sha256Hex


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lock_answers.py", description="Lock the labeller's answers of a round.")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--authoring-file", type=Path, required=True)
    parser.add_argument("--selection-file", type=Path, required=True)
    cli.add_output_args(parser)
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def commitment_paths(folder: OutputFolder, round_number: int, authoring: Path, selection: Path) -> CommitmentPaths:
    def at(base: str) -> Path:
        return folder.path_of(LayoutName.for_round(base, round_number))
    return CommitmentPaths(at("commitment_record"), at("commitment_confirmation"), at("answer_sheet"),
                           folder.path_of(LayoutName.fixed("case_input.json")), authoring, selection)


def refused(refusal: LockRefused) -> BenchmarkError:
    return BenchmarkError(MsgId.LOCK_REFUSED, reason=refusal.reason, file=refusal.file)


def main(argv: Sequence[str] | None = None, root: Path | None = None, now: Callable[[], datetime] = _utc_now) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    folder = OutputFolder.open(args)
    paths = commitment_paths(folder, args.round, args.authoring_file, args.selection_file)
    try:
        verify_commitment(paths, args.round)
    except LockRefused as refusal:
        raise refused(refusal) from None
    answers_path = folder.path_of(LayoutName.for_round("labeller_answers", args.round))
    if not answers_path.is_file():
        raise BenchmarkError(MsgId.LOCK_REFUSED, reason=CheckName("answers_missing"), file=FileLabel(answers_path.name))
    try:
        cases = load_cases(paths.case_input)
    except CaseLoadError:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(paths.case_input.name)) from None
    _, problems = parse_answers(answers_path.read_bytes(), [c.case_id for c in cases], rule_ids(base / GUIDELINE_PATH))
    reporter = Reporter()
    if problems:
        for p in problems:
            if p.case_id is not None:
                reporter.say(MsgId.ANSWER_PROBLEM, case_id=p.case_id, check=p.check)
        reporter.say(MsgId.CHECK_FAILED, file=FileLabel(answers_path.name), count=len(problems))
        return EXIT_CHECK_FAILED
    try:
        record = record_bytes(make_lock_record(args.round, answers_path, paths, now))
    except LockRefused as refusal:
        raise refused(refusal) from None
    lock_name = LayoutName.for_round("lock_record", args.round)
    if folder.path_of(lock_name).exists():
        raise BenchmarkError(MsgId.LOCK_EXISTS, file=FileLabel(str(lock_name)), existing=Sha256Hex(sha256_file(folder.path_of(lock_name))),
                             new=Sha256Hex(sha256_bytes(record)))
    label = OutputFolder(folder.folder, overwrite=False).write(lock_name, record)
    reporter.say(MsgId.CHECK_PASSED, file=label)
    return EXIT_OK
