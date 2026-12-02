"""Synthetic HelpSteer3-Preference-shaped fixture (task 17.1; R5.1, R8.6, R8.7, R22.1 to R22.5).

Every value is invented. There is no real prompt, response, reasoning or annotator, and no line copies a record of
the dataset. The layout follows the field list of the dataset card (section Preference): seven top-level keys,
``domain``, ``language``, ``context``, ``response1``, ``response2``, ``overall_preference`` and
``individual_preference``. Each entry of ``individual_preference`` holds ``score``, ``reasoning``, ``feedback1`` and
``feedback2``, the four keys of the files at the pinned revision (the card's Preference section lists the first two).

As in the card, no key identifies a sample or an annotator, so the fixture holds no ID of any kind. The three samples
hold three, two and one released judgements: the released judgements are a subset selected by the authors, and their
number is not the number of annotators. Every reasoning starts with ``REASONING_SENTINEL``.

``files()`` gives JSON Lines text with LF line ends. ``gzip_files()`` gives the same text gzip-compressed with a fixed
modification time, the form of the two in-scope files (format jsonl.gz), which the loader reads through gzip.
"""
from __future__ import annotations

import gzip
import json
from typing import Any

DATASET_ID = "helpsteer3"
TRAIN, VALIDATION = "preference/train.jsonl.gz", "preference/validation.jsonl.gz"
FILES_IN_ORDER: tuple[str, ...] = (TRAIN, VALIDATION)
KEYS: tuple[str, ...] = (
    "domain", "language", "context", "response1", "response2", "overall_preference", "individual_preference",
)
ENTRY_KEYS: tuple[str, ...] = ("score", "reasoning", "feedback1", "feedback2")
REASONING_SENTINEL = "SYNTHETIC_REASONING"
FEEDBACK_SENTINEL = "SYNTHETIC_FEEDBACK"
RESPONSE_SENTINEL = "SYNTHETIC_RESPONSE"


def _entry(score: int, text: str) -> dict[str, Any]:
    return {
        "score": score,
        "reasoning": f"{REASONING_SENTINEL} {text}",
        "feedback1": f"{FEEDBACK_SENTINEL} on response one, {text}",
        "feedback2": f"{FEEDBACK_SENTINEL} on response two, {text}",
    }


def _sample(domain: str, language: str, turns: int, overall: int, entries: list[dict[str, Any]]) -> dict[str, Any]:
    context = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"synthetic turn {index}"}
        for index in range(turns)
    ]
    return {
        "domain": domain,
        "language": language,
        "context": context,
        "response1": f"{RESPONSE_SENTINEL} one for {domain}",
        "response2": f"{RESPONSE_SENTINEL} two for {domain}",
        "overall_preference": overall,
        "individual_preference": entries,
    }


SAMPLES: dict[str, tuple[dict[str, Any], ...]] = {
    TRAIN: (
        _sample("synthetic-general", "synthetic-english", 1, -2,
                [_entry(-1, "first."), _entry(-3, "second."), _entry(-2, "third.")]),
        _sample("synthetic-code", "synthetic-language", 3, 1, [_entry(1, "first."), _entry(2, "second.")]),
    ),
    VALIDATION: (
        _sample("synthetic-multilingual", "synthetic-caf\u00e9", 1, 0, [_entry(0, "only.")]),
    ),
}


def jsonl_text(samples: tuple[dict[str, Any], ...]) -> str:
    """One JSON Lines file with LF line ends and UTF-8 text (non-ASCII characters are not escaped)."""
    return "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in samples)


def files() -> dict[str, str]:
    """Canonical path to plain JSON Lines text, in scope order."""
    return {path: jsonl_text(SAMPLES[path]) for path in FILES_IN_ORDER}


def gzip_files() -> dict[str, bytes]:
    """Canonical path to gzip-compressed bytes of the same text, with modification time 0 for fixed bytes."""
    return {path: gzip.compress(text.encode("utf-8"), mtime=0) for path, text in files().items()}


def all_samples() -> list[dict[str, Any]]:
    """Every sample, in scope order."""
    return [sample for path in FILES_IN_ORDER for sample in SAMPLES[path]]
