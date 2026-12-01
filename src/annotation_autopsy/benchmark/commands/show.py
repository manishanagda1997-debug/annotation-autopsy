"""``show_conversation.py``: print one conversation of the operational table (Req 18, 3.8).

A read-only mode: no output arguments, no file, log or cache written. It first runs the ``table`` integrity level,
then prints the conversation id, the conversation context and the `bot_response` text, and nothing else: no expert
label or code, no rater answer or id, no hidden field. An unknown id is named and exits 2.
"""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.benchmark.tools import integrity
from annotation_autopsy.benchmark.tools.output import EXIT_OK, BenchmarkError, Reporter
from annotation_autopsy.benchmark.tools.paths import repo_root
from annotation_autopsy.benchmark.vocab import ConversationId, MsgId


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="show_conversation.py", description="Print one conversation of the operational table.")
    parser.add_argument("--conversation-id", type=ConversationId, required=True)
    return parser


def main(argv: Sequence[str] | None = None, root: Path | None = None, pins: integrity.Pins | None = None,
         expected: integrity.Expectations | None = None) -> int:
    args = _parser().parse_args(argv)
    base = root if root is not None else repo_root()
    pins = pins if pins is not None else integrity.Pins.production(base)
    expected = expected if expected is not None else integrity.Expectations.production(base)
    table = integrity.check_table(integrity.InputPaths.under(base, pins), pins, expected)
    rows = table[table["conversation_id"] == args.conversation_id]
    if rows.empty:
        raise BenchmarkError(MsgId.CONVERSATION_UNKNOWN, conversation=args.conversation_id)
    first = rows.iloc[0]
    Reporter().emit_conversation(args.conversation_id, str(first["conversation_context"]), str(first["bot_response"]))
    return EXIT_OK
