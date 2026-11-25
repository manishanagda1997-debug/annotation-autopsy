"""Synthetic Measuring Hate Speech-shaped fixture (task 19.1; R5.4, R5.6, R5.11).

Every value is invented. There is no real comment, no real annotator ID and no real rating. The column names are the
143 names of the ``dataset_info`` block of the Hugging Face card at commit 5468f6e118396646b02a2f691e771f6b6d9502ea,
built here from small name lists so that they are an independent copy of the Field_Mapping rows.

The real file is Parquet. This fixture is one CSV file with the same column names, because the Parquet reader does not
exist yet (it needs the library approval of task 11.1). The tests load it through the flat CSV path with a synthetic
Scope_Decision, so they cover the mapping and the separation of research-only values and not the Parquet reader.

Sentinels for the tests: every research-only cell (every ``annotator_`` column except ``annotator_id``) holds
``ANNOTATOR_SENTINEL`` followed by the column name and the annotator, so one marker per annotator and column appears
nowhere else. Annotator IDs start with ``synannot`` and comment IDs with ``syncomment``. Every cell of a research-only
column is the same on every row of one annotator, as the loader's consistency check requires.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

DATASET_ID = "measuring_hate_speech"
FILE = "mhs_fixture.csv"
ANNOTATOR_SENTINEL = "ANNOTATOR_SENTINEL"

LEADING: tuple[str, ...] = (
    "comment_id", "annotator_id", "platform", "sentiment", "respect", "insult", "humiliate", "status", "dehumanize",
    "violence", "genocide", "attack_defend", "hatespeech", "hate_speech_score", "text", "infitms", "outfitms",
    "annotator_severity", "std_err", "annotator_infitms", "annotator_outfitms", "hypothesis",
)
ORDINAL: tuple[str, ...] = LEADING[3:13]
DERIVED_LINKED: tuple[str, ...] = ("hate_speech_score", "infitms", "outfitms", "std_err", "hypothesis")
ANNOTATOR_SCORES: tuple[str, ...] = ("annotator_severity", "annotator_infitms", "annotator_outfitms")

TARGET_SUBGROUPS: dict[str, tuple[str, ...]] = {
    "race": ("asian", "black", "latinx", "middle_eastern", "native_american", "pacific_islander", "white", "other"),
    "religion": ("atheist", "buddhist", "christian", "hindu", "jewish", "mormon", "muslim", "other"),
    "origin": ("immigrant", "migrant_worker", "specific_country", "undocumented", "other"),
    "gender": ("men", "non_binary", "transgender_men", "transgender_unspecified", "transgender_women", "women", "other"),
    "sexuality": ("bisexual", "gay", "lesbian", "straight", "other"),
    "age": ("children", "teenagers", "young_adults", "middle_aged", "seniors", "other"),
    "disability": ("physical", "cognitive", "neurological", "visually_impaired", "hearing_impaired", "unspecific", "other"),
    "politics": ("alt_right", "communist", "conservative", "democrat", "green_party", "leftist", "liberal", "libertarian",
                 "republican", "socialist", "other"),
}

ATTRIBUTE_STRINGS: tuple[str, ...] = (
    "annotator_gender", "annotator_trans", "annotator_educ", "annotator_income", "annotator_ideology",
)
ATTRIBUTE_SUFFIXES: tuple[str, ...] = (
    "gender_men", "gender_women", "gender_non_binary", "gender_prefer_not_to_say", "gender_self_describe",
    "transgender", "cisgender", "transgender_prefer_not_to_say",
    "education_some_high_school", "education_high_school_grad", "education_some_college", "education_college_grad_aa",
    "education_college_grad_ba", "education_professional_degree", "education_masters", "education_phd",
    "income_<10k", "income_10k-50k", "income_50k-100k", "income_100k-200k", "income_>200k",
    "ideology_extremeley_conservative", "ideology_conservative", "ideology_slightly_conservative", "ideology_neutral",
    "ideology_slightly_liberal", "ideology_liberal", "ideology_extremeley_liberal", "ideology_no_opinion",
    "race_asian", "race_black", "race_latinx", "race_middle_eastern", "race_native_american", "race_pacific_islander",
    "race_white", "race_other",
)
RELIGION_AND_SEXUALITY: tuple[str, ...] = (
    "religion_atheist", "religion_buddhist", "religion_christian", "religion_hindu", "religion_jewish",
    "religion_mormon", "religion_muslim", "religion_nothing", "religion_other",
    "sexuality_bisexual", "sexuality_gay", "sexuality_straight", "sexuality_other",
)


def target_columns() -> tuple[str, ...]:
    """Every target_ column in card order: the subgroups of a group, then the group column itself."""
    names: list[str] = []
    for group, subgroups in TARGET_SUBGROUPS.items():
        names += [f"target_{group}_{sub}" for sub in subgroups]
        names.append(f"target_{group}")
    return tuple(names)


def attribute_tail() -> tuple[str, ...]:
    """The annotator_ attribute columns after the last target_ column, in card order (annotator_age sits before religion)."""
    indicators = [f"annotator_{suffix}" for suffix in ATTRIBUTE_SUFFIXES]
    religion = [f"annotator_{suffix}" for suffix in RELIGION_AND_SEXUALITY]
    return (*ATTRIBUTE_STRINGS, *indicators, "annotator_age", *religion)


TARGETS: tuple[str, ...] = target_columns()
HEADER: tuple[str, ...] = (*LEADING, *TARGETS, *attribute_tail())
RESEARCH_COLUMNS: tuple[str, ...] = tuple(c for c in HEADER if c.startswith("annotator_") and c != "annotator_id")
INTERNAL_RENAMES: dict[str, str] = {
    "annotator_income_<10k": "annotator_income_lt_10k",
    "annotator_income_10k-50k": "annotator_income_10k_50k",
    "annotator_income_50k-100k": "annotator_income_50k_100k",
    "annotator_income_100k-200k": "annotator_income_100k_200k",
    "annotator_income_>200k": "annotator_income_gt_200k",
}
ANNOT_1, ANNOT_2, ANNOT_3 = "synannot01", "synannot02", "synannot03"
ANNOTATORS: tuple[str, ...] = (ANNOT_1, ANNOT_2, ANNOT_3)


def internal_name(column: str) -> str:
    return INTERNAL_RENAMES.get(column, column)


def research_marker(column: str, annotator: str) -> str:
    return f"{ANNOTATOR_SENTINEL}_{column}_{annotator}"


@dataclass(frozen=True)
class Rating:
    comment: str
    annotator: str
    text: str
    score: str
    true_targets: tuple[str, ...] = ()
    ordinal: str = "2.0"

    def derived(self, column: str) -> str:
        return self.score if column == "hate_speech_score" else f"syn_{column}_{self.comment}_{self.annotator}"

    def cell(self, column: str) -> str:
        """The value of one source column on this row."""
        if column in RESEARCH_COLUMNS:
            return research_marker(column, self.annotator)
        if column in DERIVED_LINKED:
            return self.derived(column)
        if column in TARGETS:
            return "True" if column in self.true_targets else "False"
        fixed = {"comment_id": self.comment, "annotator_id": self.annotator, "platform": "1", "text": self.text}
        return fixed.get(column, self.ordinal)

    def cells(self) -> list[str]:
        return [self.cell(column) for column in HEADER]


QUOTED_TEXT = 'Synthetic, "quoted" comment two'
RATINGS: tuple[Rating, ...] = (
    Rating("syncomment01", ANNOT_1, "Synthetic comment one", "synscore_01", ("target_race_asian", "target_race"), "1.0"),
    Rating("syncomment01", ANNOT_2, "Synthetic comment one", "synscore_01", ("target_race",), "3.0"),
    Rating("syncomment02", ANNOT_1, QUOTED_TEXT, "synscore_02", (), "0.0"),
    Rating("syncomment03", ANNOT_3, "Synthetic comment three", "synscore_03", ("target_religion_muslim", "target_religion")),
    Rating("syncomment03", ANNOT_2, "Synthetic comment three", "synscore_03", ("target_religion",), "4.0"),
    Rating("syncomment04", ANNOT_3, "Synthetic comment four", "synscore_04", ("target_politics_other", "target_politics")),
)


def csv_text(rows: tuple[Rating, ...] = RATINGS, header: tuple[str, ...] = HEADER) -> str:
    """One CSV file with LF line ends. A cell is quoted only where the CSV rules need it."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for rating in rows:
        writer.writerow(rating.cells())
    return buffer.getvalue()


def files() -> dict[str, str]:
    """Canonical path to file text."""
    return {FILE: csv_text()}


def all_ratings() -> list[tuple[int, Rating]]:
    """(1-based data-record number, rating) in load order. The header is not counted."""
    return list(enumerate(RATINGS, start=1))
