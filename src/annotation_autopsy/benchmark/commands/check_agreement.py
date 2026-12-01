"""``check_agreement.py``: author-labeller agreement and the adjudication log of a round (Req 23, 24, 28.9, 28.10).

``report`` verifies the lock (which runs the commitment chain again) and checks the gold key on disk against an
in-memory rebuild from the committed author files and against the hash in the round's commitment record (so it takes
the build inputs: ``--family-file``, ``--candidates-file``, ``--used-ids-file`` and ``--seed``) before it opens the
gold key; a refusal names
the condition and the file and reads nothing more (exit 3). It checks the answers again, then prints raw agreement,
kappa and rule agreement per split and the adjudication status. It writes ``initial_disagreements.r<N>.json`` once
(a list with other bytes is never written over, exit 3) and ``agreement_report.r<N>.json`` (the same bytes are kept;
other bytes need ``--overwrite``). Every value is computed and every refusal made before the first line is printed.
``report --print --folder F`` is read-only: it writes nothing, takes no output folder, and also prints the five
disclosure values per case. ``adjudicate`` appends one case line to ``adjudication_entries.r<N>.jsonl`` and ``invalidate-round``
appends one ``round_invalidated`` line; neither reads the gold key, and ``invalidate-round`` verifies nothing.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.case.loader import CaseLoadError, load_cases
from annotation_autopsy.benchmark.commands.build_cases import add_builder_args, regenerate
from annotation_autopsy.benchmark.commands.lock_answers import commitment_paths, refused
from annotation_autopsy.benchmark.commitment import LockRefused
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.gold.store import gold_key_problem, read_gold_key
from annotation_autopsy.benchmark.lock import verify_lock
from annotation_autopsy.benchmark.review import adjudication as log
from annotation_autopsy.benchmark.review.agreement import (
    disagreements_document,
    disclosure_rows,
    initial_disagreements,
    report_document,
    split_agreements,
    statistic,
)
from annotation_autopsy.benchmark.review.answers import parse_answers
from annotation_autopsy.benchmark.tools import cli, integrity
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_bytes, sha256_file
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_CHECK_FAILED, EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, Decision, FileLabel, MsgId, Sha256Hex

GOLD_KEY = LayoutName.fixed("gold_key.json")
CASE_INPUT = LayoutName.fixed("case_input.json")



def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="check_agreement.py", description="Author-labeller agreement and adjudication of a round.")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="agreement of a locked round")
    report.add_argument("--round", type=int, required=True)
    report.add_argument("--authoring-file", type=Path, required=True)
    report.add_argument("--selection-file", type=Path, required=True)
    add_builder_args(report)
    report.add_argument("--print", action="store_true", dest="print_only", help="read-only: print, write nothing (with --folder)")
    report.add_argument("--folder", type=Path, help="the round's folder, for --print only")
    report.add_argument("--output-folder", type=Path)
    report.add_argument("--create-output-folder", action="store_true")
    report.add_argument("--overwrite", action="store_true")
    adjudicate = commands.add_parser("adjudicate", help="append one human-entered decision for a disagreement")
    adjudicate.add_argument("--round", type=int, required=True)
    adjudicate.add_argument("--case-id", required=True)
    adjudicate.add_argument("--decision", required=True, choices=[d.value for d in Decision])
    adjudicate.add_argument("--reason", required=True)
    cli.add_output_args(adjudicate)
    invalidate = commands.add_parser("invalidate-round", help="log a round as invalid")
    invalidate.add_argument("--round", type=int, required=True)
    invalidate.add_argument("--reason", required=True)
    cli.add_output_args(invalidate)
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _date(now: Callable[[], datetime]) -> str:
    moment = now()
    if moment.tzinfo is None:
        raise ValueError("the clock must give an aware time")
    return moment.astimezone(timezone.utc).date().isoformat()


def _log_lines(folder: OutputFolder, round_number: int) -> list[log.LogLine]:
    path = folder.path_of(LayoutName.for_round("adjudication_entries", round_number))
    try:
        return log.read_log(path.read_bytes()) if path.is_file() else []
    except (log.EntryRefused, UnicodeDecodeError) as refusal:
        check = refusal.check if isinstance(refusal, log.EntryRefused) else CheckName("log_unreadable")
        raise BenchmarkError(MsgId.ENTRY_REFUSED, file=FileLabel(path.name), reason=check) from None


def _disagreement_ids(folder: OutputFolder, round_number: int) -> list[str] | None:
    path = folder.path_of(LayoutName.for_round("initial_disagreements", round_number))
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        return [str(d["case_id"]) for d in document["disagreements"]]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None


def _report(args: argparse.Namespace, base: Path, pins: integrity.Pins | None = None, expected: integrity.Expectations | None = None) -> int:
    if args.print_only:
        if args.output_folder is not None or args.create_output_folder or args.overwrite or args.folder is None:
            raise BenchmarkError(MsgId.FOLDER_NOT_FOUND)
        if not args.folder.is_dir():
            raise BenchmarkError(MsgId.FOLDER_NOT_FOUND)
        folder = OutputFolder(args.folder, overwrite=False)
    else:
        if args.folder is not None:
            raise BenchmarkError(MsgId.OUTPUT_FOLDER_MISSING)
        folder = OutputFolder.open(args)
    lines = _log_lines(folder, args.round)
    if log.invalidated(lines):
        raise BenchmarkError(MsgId.ROUND_INVALID, round=args.round, file=FileLabel(str(LayoutName.for_round("adjudication_entries", args.round))))
    paths = commitment_paths(folder, args.round, args.authoring_file, args.selection_file)
    lock_path = folder.path_of(LayoutName.for_round("lock_record", args.round))
    answers_path = folder.path_of(LayoutName.for_round("labeller_answers", args.round))
    try:
        lock = verify_lock(lock_path, answers_path, paths, args.round)
    except LockRefused as refusal:
        raise refused(refusal) from None
    try:
        cases = load_cases(paths.case_input)
    except CaseLoadError:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(str(CASE_INPUT))) from None
    case_ids = sorted(c.case_id for c in cases)
    answers, problems = parse_answers(answers_path.read_bytes(), case_ids, rule_ids(base / GUIDELINE_PATH))
    reporter = Reporter()
    if problems:
        for p in problems:
            if p.case_id is not None:
                reporter.say(MsgId.ANSWER_PROBLEM, case_id=p.case_id, check=p.check)
        reporter.say(MsgId.CHECK_FAILED, file=FileLabel(answers_path.name), count=len(problems))
        return EXIT_CHECK_FAILED
    gold_path = folder.path_of(GOLD_KEY)
    problem = gold_key_problem(lock, gold_path, paths.case_input, regenerate(args, base, pins, expected))
    if problem is not None:
        raise BenchmarkError(MsgId.GOLD_KEY_REFUSED, reason=CheckName(problem), file=FileLabel(str(GOLD_KEY)))
    try:
        gold = read_gold_key(gold_path, lock)
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(str(GOLD_KEY))) from None
    gold_ids = {g.case_id for g in gold}
    if gold_ids != set(case_ids) or len(gold) != len(gold_ids):
        raise BenchmarkError(MsgId.KEY_CASES_DIFFER, file=FileLabel(str(GOLD_KEY)), missing=len(set(case_ids) - gold_ids),
                             extra=len(gold) - len(gold_ids & set(case_ids)))
    disagreements = initial_disagreements(gold, answers)
    listed = disagreements_document(args.round, disagreements)
    splits = split_agreements(gold, answers)
    rows = disclosure_rows(gold, answers)
    listed_name = LayoutName.for_round("initial_disagreements", args.round)
    listed_bytes = canonical_json_bytes(listed)
    listed_path = folder.path_of(listed_name)
    if listed_path.is_symlink() or (listed_path.exists() and not listed_path.is_file()):
        raise BenchmarkError(MsgId.FILE_EXISTS, file=FileLabel(str(listed_name)))
    if listed_path.exists() and listed_path.read_bytes() != listed_bytes:
        raise BenchmarkError(MsgId.RECORD_FIXED, file=FileLabel(str(listed_name)), existing=Sha256Hex(sha256_file(listed_path)),
                             new=Sha256Hex(sha256_bytes(listed_bytes)))
    written_ids = _disagreement_ids(folder, args.round)
    tally = log.tally(written_ids if written_ids is not None else [d.case_id for d in disagreements], lines)
    report_name = LayoutName.for_round("agreement_report", args.round)
    report_bytes = canonical_json_bytes(report_document(args.round, sha256_file(lock_path), sha256_file(paths.record), splits, tally, rows))
    report_path = folder.path_of(report_name)
    report_changed = (report_path.is_symlink() or (report_path.exists() and not report_path.is_file())
                      or not (report_path.is_file() and report_path.read_bytes() == report_bytes))
    if not args.print_only:
        if report_changed:
            folder.check_writable(report_name)
        if not listed_path.exists():
            OutputFolder(folder.folder, overwrite=False).check_writable(listed_name)
    for s in splits:
        reporter.say(MsgId.AGREEMENT_SPLIT, split=CheckName(s.split), count=s.n, raw=statistic(s.raw), kappa=statistic(s.kappa))
        reporter.say(MsgId.CITATION_AGREEMENT, split=CheckName(s.split), exact=statistic(s.same_rules), cover=statistic(s.expected_rules_cited))
    reporter.say(MsgId.ADJUDICATION_STATUS, round=args.round, disagreements=tally.disagreements, agreed=tally.agreed,
                 rewritten=len(tally.rewritten), replaced=len(tally.replaced), unresolved=tally.unresolved, new_round=tally.new_round_needed)
    if args.print_only:
        reporter.disclose(lock, rows)
        return EXIT_OK
    if not listed_path.exists():
        OutputFolder(folder.folder, overwrite=False).write(listed_name, listed_bytes)
    if report_changed:
        folder.write(report_name, report_bytes)
    reporter.say(MsgId.CHECK_PASSED, file=FileLabel(str(report_name)))
    return EXIT_OK


def _adjudicate(args: argparse.Namespace, now: Callable[[], datetime]) -> int:
    folder = OutputFolder.open(args)
    name = LayoutName.for_round("adjudication_entries", args.round)
    lines = _log_lines(folder, args.round)
    ids = _disagreement_ids(folder, args.round)
    try:
        if ids is None:
            raise log.EntryRefused("disagreements_missing")
        log.check_case_entry(lines, ids, args.case_id, args.reason)
        line = log.case_line(args.case_id, Decision(args.decision), args.reason, _date(now))
    except log.EntryRefused as refusal:
        raise BenchmarkError(MsgId.ENTRY_REFUSED, file=FileLabel(str(name)), reason=refusal.check) from None
    label = folder.append(name, line)
    Reporter().say(MsgId.COUNT_REPORTED, file=label, count=len(lines) + 1)
    return EXIT_OK


def _invalidate(args: argparse.Namespace, now: Callable[[], datetime]) -> int:
    folder = OutputFolder.open(args)
    name = LayoutName.for_round("adjudication_entries", args.round)
    path = folder.path_of(name)
    before = path.read_bytes() if path.is_file() else b""
    if before and not before.endswith(b"\n"):
        raise BenchmarkError(MsgId.ENTRY_REFUSED, file=FileLabel(str(name)), reason=CheckName("log_unreadable"))
    try:
        line = log.invalidated_line(args.reason, _date(now))
    except log.EntryRefused as refusal:
        raise BenchmarkError(MsgId.ENTRY_REFUSED, file=FileLabel(str(name)), reason=refusal.check) from None
    label = folder.append(name, line)
    Reporter().say(MsgId.COUNT_REPORTED, file=label, count=before.count(b"\n") + 1)
    return EXIT_OK


def main(argv: Sequence[str] | None = None, root: Path | None = None, now: Callable[[], datetime] = _utc_now,
         pins: integrity.Pins | None = None, expected: integrity.Expectations | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "report":
        return _report(args, root if root is not None else repo_root(), pins, expected)
    if args.command == "adjudicate":
        return _adjudicate(args, now)
    return _invalidate(args, now)
