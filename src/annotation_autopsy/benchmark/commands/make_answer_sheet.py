"""``make_answer_sheet.py``: write the blank answer sheet and the Commitment_Record of a round, together (Req 22, 28).

Reads ``case_input.json`` and ``build_report.json`` from the output folder. Refuses, writing nothing and whatever
the flags: ``round_exists`` when the sheet or the record of the round already exists (exit 3); ``build_stale`` when
the SHA-256 of the Authoring_File or the Selection_File (read as raw bytes, never parsed) differs from the build
report (exit 3). Otherwise it builds the sheet, the instructions and the record in memory, checks the sheet for
hidden field names, and writes them. The owner then commits and pushes the record before the sheet goes out.
"""
from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from pathlib import Path

from annotation_autopsy.benchmark.case.loader import CaseLoadError, load_cases
from annotation_autopsy.benchmark.commitment import commitment_record, record_bytes
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH
from annotation_autopsy.benchmark.review.answer_sheet import hidden_names_in_sheet, instructions_bytes, sheet_bytes
from annotation_autopsy.benchmark.tools import cli
from annotation_autopsy.benchmark.tools.canonical import sha256_bytes, sha256_file, sha256_file_lf
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId, Split

PROTOCOL_PATH = Path("benchmark") / "protocol.md"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="make_answer_sheet.py", description="Write the blank answer sheet and the commitment record.")
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--split", choices=[s.value for s in Split], required=True)
    parser.add_argument("--authoring-file", type=Path, required=True)
    parser.add_argument("--selection-file", type=Path, required=True)
    parser.add_argument("--labeller-name", required=True)
    parser.add_argument("--labelled-on", required=True)
    cli.add_output_args(parser)
    return parser


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _refuse(reason: str, name: str) -> BenchmarkError:
    return BenchmarkError(MsgId.COMMITMENT_REFUSED, reason=CheckName(reason), file=FileLabel(name))


def main(argv: Sequence[str] | None = None, root: Path | None = None, now: Callable[[], datetime] = _utc_now) -> int:
    args = _parser().parse_args(argv)
    if args.round < 1 or not args.labeller_name.strip() or "\n" in args.labeller_name:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel("arguments"))
    base = root if root is not None else repo_root()
    folder = OutputFolder.open(args)
    sheet_name = LayoutName.for_round("answer_sheet", args.round)
    record_name = LayoutName.for_round("commitment_record", args.round)
    for name in (sheet_name, record_name):
        if folder.path_of(name).exists():
            raise _refuse("round_exists", str(name))
    case_path = folder.path_of(LayoutName.fixed("case_input.json"))
    report_path = folder.path_of(LayoutName.fixed("build_report.json"))
    for path in (case_path, report_path, args.authoring_file, args.selection_file):
        if not path.is_file():
            raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name) if path.name.isascii() and " " not in path.name
                                 else FileLabel("input_file"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    authoring_sha, selection_sha = sha256_file(args.authoring_file), sha256_file(args.selection_file)
    gold_sha = report.get("generated_gold_key_sha256")
    if ((authoring_sha, selection_sha, sha256_file(case_path)) != (report.get("authoring_file_sha256"), report.get("selection_file_sha256"),
                                                                  report.get("case_input_sha256"))
            or not isinstance(gold_sha, str) or re.fullmatch(r"[0-9a-f]{64}", gold_sha) is None):
        raise _refuse("build_stale", report_path.name)
    try:
        cases = load_cases(case_path)
    except CaseLoadError:
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(case_path.name)) from None
    sheet = sheet_bytes(cases, args.labeller_name.strip(), args.labelled_on)
    if hidden_names_in_sheet(sheet):
        raise BenchmarkError(MsgId.CHECK_FAILED, file=FileLabel(str(sheet_name)), count=len(hidden_names_in_sheet(sheet)))
    instructions = instructions_bytes((base / PROTOCOL_PATH).read_text(encoding="utf-8"), GUIDELINE_PATH.as_posix(),
                                      sha256_file_lf(base / GUIDELINE_PATH))
    record = commitment_record(args.round, Split(args.split), authoring_sha, selection_sha, sha256_file(case_path), sha256_bytes(sheet),
                               len(cases), now, gold_key_sha256=gold_sha)
    writer = OutputFolder(folder.folder, overwrite=folder.overwrite)
    instructions_name = LayoutName.fixed("answer_sheet_instructions.md")
    if not (folder.path_of(instructions_name).is_file() and folder.path_of(instructions_name).read_bytes() == instructions):
        writer.write(instructions_name, instructions)
    writer.write(sheet_name, sheet)
    writer.write(record_name, record_bytes(record))
    Reporter().say(MsgId.ROUND_WRITTEN, round=args.round, file=FileLabel(str(sheet_name)), count=len(cases))
    return EXIT_OK

