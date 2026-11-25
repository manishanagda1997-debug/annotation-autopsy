"""Synthetic Summarize-from-Feedback-shaped fixture (task 15.1; R2.13, R5.1, R21.1).

Every value is invented. There is no real post, summary, note, policy name or worker ID. The record layout follows the
README example of one comparison (dataset/README.md on the blob host, section Comparisons): seven top-level keys,
``info``, ``summaries``, ``choice``, ``worker``, ``batch``, ``split`` and ``extra``. Each file is JSON Lines with LF
line ends, one comparison per line, as the README describes, although the names end in ``.json``.

Sentinels for the tests: every note starts with ``NOTE_SENTINEL`` and every policy with ``POLICY_SENTINEL``, so a test
can show that notes and policies reach only the ``summary_pair`` table. Worker IDs start with ``synworker`` (not
``SIM-``, which the Shared_Table reader refuses). The fixture covers: one worker in two files, a note that is null,
a post text with a line break and a quote, both choice values, the three split values and a non-ASCII character.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

DATASET_ID = "summarize_from_feedback"
FILE_A, FILE_B = "comparisons/batch3.json", "comparisons/batch22.json"
FILES_IN_ORDER: tuple[str, ...] = (FILE_A, FILE_B)
KEYS: tuple[str, ...] = ("info", "summaries", "choice", "worker", "batch", "split", "extra")
NOTE_SENTINEL = "NOTE_SENTINEL"
POLICY_SENTINEL = "POLICY_SENTINEL"
WORKER_1, WORKER_2, WORKER_3 = "synworker01", "synworker02", "synworker03"
WORKERS: tuple[str, ...] = (WORKER_1, WORKER_2, WORKER_3)
POST_WITH_BREAK = 'Synthetic post line one\nsynthetic "quoted" line two'
NON_ASCII_TITLE = "Synthetic title caf\u00e9"


@dataclass(frozen=True)
class Comparison:
    post_id: str
    post: str
    title: str
    texts: tuple[str, str]
    notes: tuple[str | None, str | None]
    choice: int
    worker: str
    batch: str
    split: str
    confidence: int

    def record(self) -> dict[str, Any]:
        """The comparison as one JSON object with the README key order."""
        summaries = [
            {"text": text, "policy": f"{POLICY_SENTINEL}_{index}", "note": note}
            for index, (text, note) in enumerate(zip(self.texts, self.notes, strict=True))
        ]
        return {
            "info": {"id": self.post_id, "post": self.post, "title": self.title, "subreddit": "synsubreddit"},
            "summaries": summaries,
            "choice": self.choice,
            "worker": self.worker,
            "batch": self.batch,
            "split": self.split,
            "extra": {"confidence": self.confidence},
        }


COMPARISONS: dict[str, tuple[Comparison, ...]] = {
    FILE_A: (
        Comparison("synpost01", "Synthetic post one", "Synthetic title one", ("Synthetic summary 1a", "Synthetic summary 1b"),
                   (f"{NOTE_SENTINEL}_1a", f"{NOTE_SENTINEL}_1b"), 0, WORKER_1, "synbatch3", "train", 7),
        Comparison("synpost01", "Synthetic post one", "Synthetic title one", ("Synthetic summary 1c", "Synthetic summary 1d"),
                   (f"{NOTE_SENTINEL}_1c", None), 1, WORKER_2, "synbatch3", "valid1", 2),
        Comparison("synpost02", POST_WITH_BREAK, NON_ASCII_TITLE, ("Synthetic summary 2a", "Synthetic summary 2b"),
                   (None, None), 1, WORKER_1, "synbatch3", "valid2", 9),
    ),
    FILE_B: (
        Comparison("synpost03", "Synthetic post three", "Synthetic title three", ("Synthetic summary 3a", "Synthetic summary 3b"),
                   (f"{NOTE_SENTINEL}_3a", f"{NOTE_SENTINEL}_3b"), 0, WORKER_3, "synbatch22", "valid2", 5),
        Comparison("synpost04", "Synthetic post four", "Synthetic title four", ("Synthetic summary 4a", "Synthetic summary 4b"),
                   (f"{NOTE_SENTINEL}_4a", f"{NOTE_SENTINEL}_4b"), 1, WORKER_1, "synbatch22", "train", 1),
    ),
}


def jsonl_text(rows: tuple[Comparison, ...]) -> str:
    """One JSON Lines file with LF line ends and UTF-8 text (non-ASCII characters are not escaped)."""
    return "".join(json.dumps(c.record(), ensure_ascii=False) + "\n" for c in rows)


def files() -> dict[str, str]:
    """Canonical path to file text, in scope order."""
    return {path: jsonl_text(COMPARISONS[path]) for path in FILES_IN_ORDER}


def all_comparisons() -> list[tuple[str, int, Comparison]]:
    """(file, 1-based record number, comparison) in load order."""
    return [(path, number, c) for path in FILES_IN_ORDER for number, c in enumerate(COMPARISONS[path], start=1)]


def compact(value: Any) -> str:
    """Compact JSON text as the loader writes a nested value: no spaces, key order kept, non-ASCII kept."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
