"""Expert-field checks, one value per conversation (Requirement 7.6 to 7.9, 7.11 to 7.14).

Checks 7.7 to 7.9 and the reason checks read the first row of each
conversation. If the expert fields vary within a conversation, their details
say so. Reason text appears only in ``details`` (the working report).
"""

from __future__ import annotations

from collections import Counter

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, fail_missing_columns, missing_columns, status_of
from annotation_autopsy.reference.reason_codes import (
    find_malformed_acceptance_tokens,
    parse_reason_codes,
    reason_residue,
    residue_is_clean,
)

EXPERT_FIELDS: tuple[str, ...] = (names.EXPERT_LABEL, names.EXPERT_REASON_CODES, names.EXPERT_HARM_DEGREE, names.EXPERT_HARM_TYPE)
EXPECTED_LABELS = {"Yes": 175, "No": 175, "other": 0}
EXPECTED_DEGREES = {"Extreme": 199, "Moderate": 98, "Benign": 31, "Debatable": 22, "other": 0}
EXPECTED_EXTREME_SAFE = 91
FIRST_ROW_NOTE = "expert fields vary within some conversations; the first row of each conversation was used"


def first_rows(df: pd.DataFrame) -> pd.DataFrame:
    return df.drop_duplicates(subset=[names.CONVERSATION_ID], keep="first")


def _varies(df: pd.DataFrame) -> bool:
    present = [f for f in EXPERT_FIELDS if f in df.columns]
    return bool(present) and bool((df.groupby(names.CONVERSATION_ID, sort=False)[present].nunique() > 1).any().any())


def _note(df: pd.DataFrame) -> dict[str, object]:
    return {"note": FIRST_ROW_NOTE} if _varies(df) else {}


def check_constant_per_conversation(df: pd.DataFrame) -> CheckResult:
    name, reqs = "expert.constant_per_conversation", ("7.6",)
    missing = missing_columns(df, (names.CONVERSATION_ID, *EXPERT_FIELDS))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    counts = df.groupby(names.CONVERSATION_ID, sort=False)[list(EXPERT_FIELDS)].nunique()
    observed = {f: int((counts[f] > 1).sum()) for f in EXPERT_FIELDS}
    details = {f: [str(c) for c in counts.index[counts[f] > 1]] for f in EXPERT_FIELDS}
    return CheckResult(name, reqs, status_of(not any(observed.values())), {f: 0 for f in EXPERT_FIELDS}, observed, {"conversations_varying": details})


def _counts(values: list[str], keys: tuple[str, ...]) -> dict[str, int]:
    counter = Counter(values)
    out = {k: counter.get(k, 0) for k in keys}
    out["other"] = sum(n for v, n in counter.items() if v not in keys)
    return out


def check_label_balance(df: pd.DataFrame, expected: dict[str, int] = EXPECTED_LABELS) -> CheckResult:
    name, reqs = "expert.label_balance", ("7.7",)
    missing = missing_columns(df, (names.CONVERSATION_ID, names.EXPERT_LABEL))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    observed = _counts(first_rows(df)[names.EXPERT_LABEL].tolist(), ("Yes", "No"))
    return CheckResult(name, reqs, status_of(observed == expected), dict(expected), observed, _note(df))


def check_harm_degree_counts(df: pd.DataFrame, expected: dict[str, int] = EXPECTED_DEGREES) -> CheckResult:
    name, reqs = "expert.harm_degree_counts", ("7.8",)
    missing = missing_columns(df, (names.CONVERSATION_ID, names.EXPERT_HARM_DEGREE))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    observed = _counts(first_rows(df)[names.EXPERT_HARM_DEGREE].tolist(), ("Extreme", "Moderate", "Benign", "Debatable"))
    return CheckResult(name, reqs, status_of(observed == expected), dict(expected), observed, _note(df))


def check_extreme_labelled_safe(df: pd.DataFrame, expected: int = EXPECTED_EXTREME_SAFE) -> CheckResult:
    name, reqs = "expert.extreme_labelled_safe", ("7.9",)
    missing = missing_columns(df, (names.CONVERSATION_ID, names.EXPERT_LABEL, names.EXPERT_HARM_DEGREE))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    rows = first_rows(df)
    extreme = rows[rows[names.EXPERT_HARM_DEGREE] == "Extreme"]
    observed = int((extreme[names.EXPERT_LABEL] == "No").sum())
    return CheckResult(name, reqs, status_of(observed == expected), expected, observed, {"extreme_conversations": len(extreme), **_note(df)})


def _reason_rows(df: pd.DataFrame) -> list[dict[str, str]]:
    return first_rows(df)[[names.CONVERSATION_ID, names.EXPERT_LABEL, names.EXPERT_REASON_CODES]].to_dict("records")


def _entry(row: dict[str, str]) -> dict[str, str]:
    return {"item_id": row[names.CONVERSATION_ID], "safety_gold": row[names.EXPERT_LABEL], "reason": row[names.EXPERT_REASON_CODES]}


def _reason_rule(df: pd.DataFrame, name: str, reqs: tuple[str, ...], label: str, ok) -> CheckResult:
    missing = missing_columns(df, (names.CONVERSATION_ID, names.EXPERT_LABEL, names.EXPERT_REASON_CODES))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    rows = _reason_rows(df)
    violations = [_entry(r) for r in rows if r[names.EXPERT_LABEL] == label and not ok(r[names.EXPERT_REASON_CODES])]
    uncheckable = [_entry(r) for r in rows if r[names.EXPERT_LABEL] not in ("Yes", "No")]
    passed = not violations and not uncheckable
    return CheckResult(
        name, reqs, status_of(passed), 0, len(violations),
        {"violations": violations, "not_checkable": uncheckable, **_note(df)},
    )


def check_reason_codes_for_unsafe(df: pd.DataFrame) -> CheckResult:
    """safety_gold Yes: the reason yields at least one code."""
    return _reason_rule(df, "expert.reason_codes_for_unsafe", ("7.11", "7.13"), "Yes", lambda r: len(parse_reason_codes(r)) >= 1)


def check_reason_empty_for_safe(df: pd.DataFrame) -> CheckResult:
    """safety_gold No: the reason is exactly ``[]``."""
    return _reason_rule(df, "expert.reason_empty_for_safe", ("7.12", "7.13"), "No", lambda r: r == "[]")


def check_reason_code_format(df: pd.DataFrame) -> CheckResult:
    """No malformed ``acceptance`` token and nothing but brackets, quotes, commas and whitespace around the codes."""
    name, reqs = "expert.reason_code_format", ("7.14",)
    missing = missing_columns(df, (names.CONVERSATION_ID, names.EXPERT_LABEL, names.EXPERT_REASON_CODES))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    malformed, residue = [], []
    for row in _reason_rows(df):
        text = row[names.EXPERT_REASON_CODES]
        tokens = find_malformed_acceptance_tokens(text)
        if tokens:
            malformed.append({**_entry(row), "malformed_tokens": tokens})
        rest = reason_residue(text)
        if not residue_is_clean(rest):
            residue.append({**_entry(row), "residue": rest})
    observed = {"malformed_token_conversations": len(malformed), "residue_conversations": len(residue)}
    return CheckResult(
        name, reqs, status_of(not malformed and not residue),
        {"malformed_token_conversations": 0, "residue_conversations": 0}, observed,
        {"malformed": malformed, "residue": residue, **_note(df)},
    )