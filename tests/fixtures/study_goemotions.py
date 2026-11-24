"""Synthetic GoEmotions-shaped fixture (task 14.1; R5.1, R7.3, R7.7).

Every value is invented. There is no real comment, no real Reddit username, no real rater ID and no real timestamp.
The three files use the header that was read from the real files on 2026-11-24 (names only, no data row): 37 names
in one fixed order, the same in all three files.

Sentinels for the tests: every ``author`` cell starts with ``AUTHOR_SENTINEL`` and every ``created_utc`` cell is a
distinct ten-digit number that appears nowhere else. Rater IDs start with ``synrater`` (not ``SIM-``, which the
Shared_Table reader refuses).

The cell encoding of ``example_very_unclear`` in the real files is not documented, so the fixture uses 0 and 1 and
the tests make no claim about the real encoding. The fixture covers: a comment with two ratings in one file, a
comment whose ratings are in two files, a quoted cell with a comma and a quote, a quoted cell with a line break
(one record), a rating with the unclear flag and no emotion, a rating with Neutral, and a rating with no emotion
and no flag.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

DATASET_ID = "goemotions"
FILE_1, FILE_2, FILE_3 = "goemotions_1.csv", "goemotions_2.csv", "goemotions_3.csv"
FILES_IN_ORDER: tuple[str, ...] = (FILE_1, FILE_2, FILE_3)

EMOTIONS: tuple[str, ...] = (
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion", "curiosity", "desire",
    "disappointment", "disapproval", "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief", "joy",
    "love", "nervousness", "optimism", "pride", "realization", "relief", "remorse", "sadness", "surprise",
)
NEUTRAL = "neutral"
LABEL_COLUMNS: tuple[str, ...] = (*EMOTIONS, NEUTRAL)
HEADER: tuple[str, ...] = (
    "text", "id", "author", "subreddit", "link_id", "parent_id", "created_utc", "rater_id", "example_very_unclear",
    *LABEL_COLUMNS,
)
AUTHOR_SENTINEL = "AUTHOR_SENTINEL"


@dataclass(frozen=True)
class Rating:
    text: str
    comment_id: str
    author: str
    subreddit: str
    created: str
    rater: str
    unclear: str
    selected: tuple[str, ...]
    link_id: str = "synlink01"
    parent_id: str = "synparent01"

    def cells(self) -> list[str]:
        flags = ["1" if name in self.selected else "0" for name in LABEL_COLUMNS]
        return [self.text, self.comment_id, self.author, self.subreddit, self.link_id, self.parent_id,
                self.created, self.rater, self.unclear, *flags]


RATER_1, RATER_2, RATER_3 = "synrater01", "synrater02", "synrater03"
RATERS: tuple[str, ...] = (RATER_1, RATER_2, RATER_3)
CREATED: dict[str, str] = {
    "syn0001": "1700000101", "syn0002": "1700000202", "syn0003": "1700000303",
    "syn0004": "1700000404", "syn0005": "1700000505",
}
EMBEDDED_LINE_BREAK = "Synthetic line one\nsynthetic line two"
QUOTED_TEXT = 'Synthetic, "quoted" comment two'

RATINGS: dict[str, tuple[Rating, ...]] = {
    FILE_1: (
        Rating("Synthetic comment one", "syn0001", f"{AUTHOR_SENTINEL}_01", "synsub_a", CREATED["syn0001"], RATER_1, "0",
               ("admiration", "gratitude")),
        Rating("Synthetic comment one", "syn0001", f"{AUTHOR_SENTINEL}_01", "synsub_a", CREATED["syn0001"], RATER_2, "0",
               ("admiration",)),
        Rating(QUOTED_TEXT, "syn0002", f"{AUTHOR_SENTINEL}_02", "synsub_b", CREATED["syn0002"], RATER_1, "1", ()),
    ),
    FILE_2: (
        Rating(EMBEDDED_LINE_BREAK, "syn0003", f"{AUTHOR_SENTINEL}_03", "synsub_a", CREATED["syn0003"], RATER_3, "0",
               (NEUTRAL,)),
        Rating("Synthetic comment four", "syn0004", f"{AUTHOR_SENTINEL}_04", "synsub_c", CREATED["syn0004"], RATER_2, "0",
               ("joy",)),
    ),
    FILE_3: (
        Rating("Synthetic comment four", "syn0004", f"{AUTHOR_SENTINEL}_04", "synsub_c", CREATED["syn0004"], RATER_1, "0",
               ("joy", "love")),
        Rating("Synthetic comment five", "syn0005", f"{AUTHOR_SENTINEL}_05", "synsub_b", CREATED["syn0005"], RATER_3, "0", ()),
    ),
}


def csv_text(rows: tuple[Rating, ...], header: tuple[str, ...] = HEADER) -> str:
    """One CSV file with LF line ends. A cell is quoted only where the CSV rules need it."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for rating in rows:
        writer.writerow(rating.cells())
    return buffer.getvalue()


def files() -> dict[str, str]:
    """Canonical path to file text, in the order 1, 2, 3."""
    return {path: csv_text(RATINGS[path]) for path in FILES_IN_ORDER}


def all_ratings() -> list[tuple[str, int, Rating]]:
    """(file, 1-based data-record number, rating) in load order. The header is not counted."""
    return [(path, number, rating) for path in FILES_IN_ORDER for number, rating in enumerate(RATINGS[path], start=1)]
