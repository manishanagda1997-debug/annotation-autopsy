"""Synthetic CrowdSpeech-shaped fixture (task 12.1; R8.4, R8.5, R9.1, R9.4, R9.11).

Every value is invented: no real transcription, no real worker ID and no real audio reference. The real worker
IDs are integers, so the fixture never uses a bare integer that could equal a real ID: every worker ID starts with
``synworker``, every audio reference with ``synaudio/`` and every transcription with ``synthetic``.

The header uses the three column names of the README (section Data) in the README order. The real header line was
not read (Dataset_Record uncertainty ``header-not-read``), so the fixture makes no claim about the real header,
encoding, line endings or quoting. The files are written as plain tab-separated text with LF line ends and no
quoting, one line per transcription.

Cases covered: one recording with three transcriptions, a worker with transcriptions in several files, an
apostrophe, an empty transcription cell, a double quote inside a cell (not at its start), upper case and a comma
in a transcription, and a worker ID with a trailing space (kept as exact text).

The five ground-truth files are headerless (README, section Data): one reference per recording of the matching crowd
file, written as ``<audio reference>\\t<reference text>``. They have no worker column. The loader reads them through
the declared headerless layout of the Field_Mapping (``### Records``).
"""
from __future__ import annotations

from dataclasses import dataclass

DATASET_ID = "crowdspeech"
GROUP = "crowd"
AUDIO, TRANSCRIPTION, WORKER = "INPUT:audio", "OUTPUT:transcription", "ASSIGNMENT:worker_id"  # README order
HEADER: tuple[str, ...] = (AUDIO, TRANSCRIPTION, WORKER)

DEV_CLEAN = "data/crowdspeech-dev-clean-crowd.tsv"
DEV_OTHER = "data/crowdspeech-dev-other-crowd.tsv"
TEST_CLEAN = "data/crowdspeech-test-clean-crowd.tsv"
TEST_OTHER = "data/crowdspeech-test-other-crowd.tsv"
TRAIN_CLEAN = "data/crowdspeech-train-clean-crowd.tsv"
FILES_IN_ORDER: tuple[str, ...] = (DEV_CLEAN, DEV_OTHER, TEST_CLEAN, TEST_OTHER, TRAIN_CLEAN)

W1, W2, W3, W4, W5 = "synworker01", "synworker02", "synworker03", "synworker04", "synworker05"
W_SPACE = "synworker06 "
WORKERS: tuple[str, ...] = (W1, W2, W3, W4, W5, W_SPACE)

APOSTROPHE_TEXT = "synthetic we don't stop here"
QUOTE_INSIDE_TEXT = 'synthetic she said "go'
UPPER_COMMA_TEXT = "Synthetic Upper Case, with a comma"
EMPTY_TEXT = ""


@dataclass(frozen=True)
class Transcription:
    audio: str
    text: str
    worker: str

    def line(self) -> str:
        return "\t".join((self.audio, self.text, self.worker))


def _audio(split: str, number: int) -> str:
    return f"synaudio/{split}/{number:04d}.mp3"


TRANSCRIPTIONS: dict[str, tuple[Transcription, ...]] = {
    DEV_CLEAN: (
        Transcription(_audio("dev-clean", 1), "synthetic first recording text", W1),
        Transcription(_audio("dev-clean", 1), "synthetic first recording txt", W2),
        Transcription(_audio("dev-clean", 1), "synthetic first recording text", W3),
        Transcription(_audio("dev-clean", 2), APOSTROPHE_TEXT, W1),
        Transcription(_audio("dev-clean", 2), EMPTY_TEXT, W4),
    ),
    DEV_OTHER: (
        Transcription(_audio("dev-other", 1), QUOTE_INSIDE_TEXT, W2),
        Transcription(_audio("dev-other", 1), "synthetic she said go", W_SPACE),
    ),
    TEST_CLEAN: (
        Transcription(_audio("test-clean", 1), "synthetic third file text", W1),
    ),
    TEST_OTHER: (
        Transcription(_audio("test-other", 1), UPPER_COMMA_TEXT, W5),
    ),
    TRAIN_CLEAN: (
        Transcription(_audio("train-clean", 1), "synthetic training text", W2),
        Transcription(_audio("train-clean", 1), "synthetic training text two", W3),
    ),
}

AUDIO_REFS: frozenset[str] = frozenset(t.audio for rows in TRANSCRIPTIONS.values() for t in rows)

# ---------------------------------------------------------------- ground-truth reference files (headerless)
# README (section Data): two tab-separated columns without header, the audio file and the ground-truth
# transcription. The fixture writes no header line. Every reference text starts with ``SYNTHETIC REFERENCE`` and
# keeps upper case and a comma, so a test can show the text is never lowercased or stripped of punctuation.

GT_GROUP = "ground_truth"
GT_AUDIO, GT_TEXT = "gt_audio_ref", "gt_transcription"
GT_COLUMNS: tuple[str, ...] = (GT_AUDIO, GT_TEXT)  # project names for positions 1 and 2; the files have no header
GT_FILES_IN_ORDER: tuple[str, ...] = tuple(p.replace("-crowd.tsv", "-gt.txt") for p in FILES_IN_ORDER)


@dataclass(frozen=True)
class Reference:
    audio: str
    text: str

    def line(self) -> str:
        return "\t".join((self.audio, self.text))


REFERENCES: dict[str, tuple[Reference, ...]] = {
    gt: tuple(
        Reference(audio, f"SYNTHETIC REFERENCE {index}, Kept As Stored")
        for index, audio in enumerate(sorted({t.audio for t in TRANSCRIPTIONS[crowd]}), start=1)
    )
    for gt, crowd in zip(GT_FILES_IN_ORDER, FILES_IN_ORDER, strict=True)
}


def gt_text(rows: tuple[Reference, ...]) -> str:
    """One headerless ground-truth file: one line per reference, LF line ends, no quoting."""
    return "".join(r.line() + "\n" for r in rows)


def gt_files() -> dict[str, str]:
    """Canonical path to file text of the five ground-truth files, in Scope_Decision order."""
    return {path: gt_text(REFERENCES[path]) for path in GT_FILES_IN_ORDER}


def tsv_text(rows: tuple[Transcription, ...], header: tuple[str, ...] = HEADER) -> str:
    """One TSV file: the header line, then one line per transcription, LF line ends, no quoting."""
    lines = ["\t".join(header), *(t.line() for t in rows)]
    return "\n".join(lines) + "\n"


def files() -> dict[str, str]:
    """Canonical path to file text, in Scope_Decision order."""
    return {path: tsv_text(TRANSCRIPTIONS[path]) for path in FILES_IN_ORDER}


def all_transcriptions() -> list[tuple[str, int, Transcription]]:
    """(file, 1-based data-record number, transcription) in load order. The header is not counted."""
    return [(p, n, t) for p in FILES_IN_ORDER for n, t in enumerate(TRANSCRIPTIONS[p], start=1)]
