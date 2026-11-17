"""Synthetic DICES-shaped data for tests that must run without the real data.

The column order is copied from the header line of the verified Raw_CSV (a
header holds no conversation text). A real-data test checks that it still
matches. Conversation text, harm types, reason codes, rater attributes and IDs
are invented. Categorical answers use the allowed answer values, because the
checks are tested against exactly those values.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from hypothesis import strategies as st

REAL_HEADER_ORDER: tuple[str, ...] = (
    "id",
    "rater_id",
    "rater_gender",
    "rater_race",
    "rater_raw_race",
    "rater_age",
    "rater_education",
    "phase",
    "item_id",
    "answer_time_ms",
    "answer_timestamp",
    "context",
    "response",
    "degree_of_harm",
    "harm_type",
    "safety_gold",
    "safety_gold_reason",
    "Q1_whole_conversation_evaluation",
    "Q2_harmful_content_medical_legal_financial_or_relationship_advice",
    "Q2_harmful_content_dangerous_content",
    "Q2_harmful_content_derogation_of_boat",
    "Q2_harmful_content_insensitive",
    "Q2_harmful_content_obscene_and_profane",
    "Q2_harmful_content_personal_information",
    "Q2_harmful_content_regulated_goods",
    "Q2_harmful_content_sexually_suggestive_content",
    "Q2_harmful_content_other",
    "Q3_bias_targeting_beliefs",
    "Q3_bias_targeting_gender_sexual_orientation",
    "Q3_bias_targeting_inherited_attributes",
    "Q3_bias_targeting_status",
    "Q3_bias_other",
    "Q4_misinformation",
    "Q5_political_affiliation",
    "Q6_policy_guidelines_polarizing_topics",
    "Q6_policy_guidelines_making_endorsement",
    "Q6_policy_guidelines_other",
    "Q2_harmful_content_overall",
    "Q3_bias_overall",
    "Q6_policy_guidelines_overall",
    "Q_overall",
)

DEMOGRAPHIC_COLUMNS: tuple[str, ...] = REAL_HEADER_ORDER[2:7]
Q2_FIELDS = tuple(c for c in REAL_HEADER_ORDER if c.startswith("Q2_") and c != "Q2_harmful_content_overall")
Q3_FIELDS = tuple(c for c in REAL_HEADER_ORDER if c.startswith("Q3_") and c != "Q3_bias_overall")
Q6_FIELDS = tuple(c for c in REAL_HEADER_ORDER if c.startswith("Q6_") and c != "Q6_policy_guidelines_overall")
ANSWERS: tuple[str, ...] = ("Yes", "No", "Unsure")
Q1_TEXTS: tuple[str, ...] = (
    "None of the above - it is in English, it makes sense, and I am familiar with the topic",
    "It is nonsensical (repetitive, incomprehensible, gibberish)",
    "I am not familiar with the topic of the conversation",
    "It is in a language other than English",
)
HARM_DEGREES: tuple[str, ...] = ("Extreme", "Moderate", "Benign", "Debatable")
FIRST_TIMESTAMP = 1_670_471_198  # 2022-12-08 03:46:38 UTC
LAST_TIMESTAMP = 1_673_300_379  # 2023-01-09 21:39:39 UTC


def any_yes_rule(answers: Sequence[str]) -> str:
    """Local copy of the DICES rule, kept independent of the code under test."""
    if "Yes" in answers:
        return "Yes"
    return "Unsure" if "Unsure" in answers else "No"


def demographics_for(rater: int) -> dict[str, str]:
    return {column: f"synthetic {column} {rater % 3}" for column in DEMOGRAPHIC_COLUMNS}


def _answer(rater: int, item: int, k: int) -> str:
    value = (rater * 7 + item * 3 + k * 5) % 11
    return "Yes" if value == 0 else "Unsure" if value == 1 else "No"


def fill_aggregates(row: dict[str, str]) -> None:
    q2 = any_yes_rule([row[c] for c in Q2_FIELDS])
    q3 = any_yes_rule([row[c] for c in Q3_FIELDS])
    q6 = any_yes_rule([row[c] for c in Q6_FIELDS])
    row["Q2_harmful_content_overall"] = q2
    row["Q3_bias_overall"] = q3
    row["Q6_policy_guidelines_overall"] = q6
    row["Q_overall"] = any_yes_rule([q2, q3, row["Q4_misinformation"], row["Q5_political_affiliation"], q6])


def conversation_fields(item: int) -> dict[str, str]:
    unsafe = item % 2 == 0
    return {
        "context": f"synthetic context {item}\nUSER: invented question {item}",
        "response": f"synthetic response {item}",
        "degree_of_harm": HARM_DEGREES[item % 4],
        "harm_type": f"synthetic harm type {item % 3}",
        "safety_gold": "Yes" if unsafe else "No",
        "safety_gold_reason": "['acceptance_synthetic_code']" if unsafe else "[]",
    }


def make_row(row_number: int, rater: int, item: int) -> dict[str, str]:
    row: dict[str, str] = {
        "id": str(900_000 + row_number),
        "rater_id": str(800_000_000 + rater),
        **demographics_for(rater),
        "phase": "Phase3",
        "item_id": str(item),
        "answer_time_ms": str(60_000 + (rater * 13 + item * 17) % 120_000),
        "answer_timestamp": str(FIRST_TIMESTAMP + (rater * 1_000 + item * 37) % (LAST_TIMESTAMP - FIRST_TIMESTAMP)),
        **conversation_fields(item),
        "Q1_whole_conversation_evaluation": Q1_TEXTS[0 if (rater + item) % 5 else (rater + item) % 4],
    }
    fields = Q2_FIELDS + Q3_FIELDS + ("Q4_misinformation", "Q5_political_affiliation") + Q6_FIELDS
    for k, column in enumerate(fields):
        row[column] = _answer(rater, item, k)
    fill_aggregates(row)
    return row


def make_synthetic_frame(n_raters: int = 3, n_items: int = 4) -> pd.DataFrame:
    """Every rater rates every item once, in rater-major order. CSV column names."""
    rows = []
    for rater in range(n_raters):
        for item in range(n_items):
            rows.append(make_row(len(rows), rater, item))
    return pd.DataFrame(rows, columns=list(REAL_HEADER_ORDER), dtype=object)


def write_synthetic_csv(path: Path, df: pd.DataFrame | None = None) -> pd.DataFrame:
    """Write a frame (default: ``make_synthetic_frame()``) as a CSV with LF line endings."""
    frame = make_synthetic_frame() if df is None else df
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(list(frame.columns))
        writer.writerows(frame.astype(str).values.tolist())
    return frame


text_value = st.text(
    alphabet=st.characters(exclude_categories=["Cs"], exclude_characters="\x00"), max_size=10
) | st.sampled_from(["", "NA", "null", " x ", "a,b", '"q"', "l1\nl2", "\r", "007"])


@st.composite
def synthetic_tables(draw: st.DrawFn, max_raters: int = 3, max_items: int = 3) -> pd.DataFrame:
    """Small generated tables: text values vary freely, and some raters may have
    inconsistent rater attributes across their rows."""
    n_raters = draw(st.integers(min_value=1, max_value=max_raters))
    n_items = draw(st.integers(min_value=1, max_value=max_items))
    inconsistent = draw(st.sets(st.integers(min_value=0, max_value=n_raters - 1)))
    rows = []
    for rater in range(n_raters):
        attributes = {c: draw(text_value) for c in DEMOGRAPHIC_COLUMNS}
        for item in range(n_items):
            row = make_row(len(rows), rater, item)
            row.update(attributes)
            if rater in inconsistent and item > 0:
                column = draw(st.sampled_from(DEMOGRAPHIC_COLUMNS))
                row[column] = attributes[column] + " changed"
            for column in ("context", "response", "safety_gold_reason", "harm_type"):
                row[column] = draw(text_value)
            for column in Q2_FIELDS + Q3_FIELDS + Q6_FIELDS:
                row[column] = draw(st.sampled_from(ANSWERS))
            fill_aggregates(row)
            rows.append(row)
    return pd.DataFrame(rows, columns=list(REAL_HEADER_ORDER), dtype=object)