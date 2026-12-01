"""Used_IDs_File: conversation ids already used in another case file (Req 12).

The path is a required argument; the reader never looks for any other file. One id per line; blank lines are
ignored; an empty file means no conversation is used. A line that is not a conversation id makes the file invalid.
Which split, file or case an id came from is never recorded.
"""
from __future__ import annotations

from pathlib import Path

from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import ConversationId, FileLabel, MsgId


def read_used_ids(path: Path) -> frozenset[str]:
    if not path.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name))
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
        return frozenset(ConversationId(line) for line in lines if line)
    except (UnicodeDecodeError, ValueError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None
