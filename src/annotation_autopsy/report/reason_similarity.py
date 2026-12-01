"""Descriptive similarity of the reasons of each simulated worker (simulation plan, section 8).

The Broder resemblance of two reasons is the overlap of their word sets, ``|A & B| / |A | B|``, between 0 and 1.
A word is a maximal run of the characters ``a`` to ``z`` and ``0`` to ``9`` after the reason is lower-cased, so
punctuation and spacing do not count. For each worker, every unordered pair of its reasons (one reason per task)
is scored and the scores are averaged. For each pattern, the worker means are averaged, so each worker counts
once. A reason with no word is left out and counted; a worker with fewer than two usable reasons has no pairs and
is counted apart.

The measure is descriptive only. It has no threshold, gives no verdict, and is not read by any Detector.
"""
from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations
from pathlib import Path
from typing import Any

WORD = re.compile(r"[a-z0-9]+")
NOTE = (
    "Descriptive only. The resemblance of two reasons is the overlap of their word sets. It has no threshold, "
    "gives no verdict about any worker, and is not read by any Detector."
)
RULE = (
    "Words are the maximal runs of a-z and 0-9 in the lower-cased reason. Per worker: the mean resemblance "
    "|A & B| / |A | B| over every unordered pair of its reasons, one reason per task. Per pattern: the mean of "
    "the worker means. Reasons with no word and workers with fewer than two usable reasons are counted apart."
)


def word_set(text: str) -> frozenset[str]:
    """The set of words of one reason."""
    return frozenset(WORD.findall(text.lower()))


def resemblance(a: frozenset[str], b: frozenset[str]) -> float:
    """Broder resemblance of two non-empty word sets."""
    if not a or not b:
        raise ValueError("the resemblance is defined here only for two non-empty word sets")
    return len(a & b) / len(a | b)


def worker_mean(reasons: Sequence[str]) -> tuple[float | None, int, int, int]:
    """(mean over pairs or None, usable reasons, pairs, reasons left out for having no word)."""
    sets = [word_set(r) for r in reasons]
    usable = [s for s in sets if s]
    pairs = list(combinations(usable, 2))
    if not pairs:
        return None, len(usable), 0, len(sets) - len(usable)
    return sum(resemblance(a, b) for a, b in pairs) / len(pairs), len(usable), len(pairs), len(sets) - len(usable)


def read_reasons(records: Path) -> dict[str, list[str]]:
    """One reason per (worker, task), in file order. Repeated rows of one task carry the same reason."""
    reasons: dict[str, dict[str, str]] = {}
    with records.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            tasks = reasons.setdefault(row["worker_id"], {})
            known = tasks.setdefault(row["task_id"], row["reason"])
            if known != row["reason"]:
                raise ValueError(f"records.csv: one task of a worker has two different reasons ({row['task_id']})")
    return {worker: list(tasks.values()) for worker, tasks in reasons.items()}


def read_patterns(ground_truth: Path) -> dict[str, str]:
    with ground_truth.open(encoding="utf-8", newline="") as handle:
        return {row["worker_id"]: row["pattern_id"] for row in csv.DictReader(handle)}


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def summarise(reasons: Mapping[str, Sequence[str]], patterns: Mapping[str, str]) -> dict[str, Any]:
    """Per pattern: workers, reasons, pairs, the mean of the worker means, and the lowest and highest worker mean."""
    unknown = sorted(set(reasons) ^ set(patterns))
    if unknown:
        raise ValueError(f"records and ground truth name different workers ({len(unknown)} differ)")
    table: dict[str, Any] = {}
    for pattern in sorted(set(patterns.values())):
        means: list[float] = []
        usable = pairs = no_word = short = 0
        workers = sorted(w for w, p in patterns.items() if p == pattern)
        for worker in workers:
            mean, n_usable, n_pairs, n_empty = worker_mean(reasons[worker])
            usable, pairs, no_word = usable + n_usable, pairs + n_pairs, no_word + n_empty
            if mean is None:
                short += 1
            else:
                means.append(mean)
        table[pattern] = {
            "workers": len(workers),
            "workers_left_out_fewer_than_two_reasons": short,
            "reasons_used": usable,
            "reasons_left_out_no_word": no_word,
            "pairs": pairs,
            "mean_of_worker_means": _round(sum(means) / len(means)) if means else None,
            "lowest_worker_mean": _round(min(means)) if means else None,
            "highest_worker_mean": _round(max(means)) if means else None,
        }
    return table


def document(group: str, table: Mapping[str, Any], inputs: Iterable[tuple[str, str]]) -> dict[str, Any]:
    return {"group": group, "measure": "broder_resemblance_of_word_sets", "rule": RULE, "note": NOTE,
            "inputs": {name: digest for name, digest in inputs}, "patterns": dict(table)}
