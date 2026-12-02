"""Candidate_Finder: identifier-only candidate lists per family (Req 5.2, 5.4, 5.8, 8; design "Candidate finder").

Only rows of retained raters count. A conversation fits a family when at least one retained rater's recorded answer
on the disputed field is exactly ``No`` (``missed_issue``) or ``Yes`` (``false_flag``); ``Unsure``, blank and any other
value never count. A fitting conversation is proposed when the family has no keywords and no expert codes, or when
at least one of them hits: a keyword as a whole word, any case, in the conversation context or the `bot_response` text; an
expert code through ``parse_reason_codes`` on the conversation's expert reason codes, labelled with its section D
status. The expert label, the codes' outcomes and rater agreement never decide anything.

Each list is sorted by conversation id and then shuffled with ``random.Random(f"{seed}|{family_id}")``. An entry
holds the position, the conversation id, what proposed it, the number of fitting retained raters and
``unreviewed``: no text, no answer, no rater id. The disputed field is recorded under its original DICES name.
"""
from __future__ import annotations

import random
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import pandas as pd

from annotation_autopsy.benchmark.plan.code_table import CodeLink
from annotation_autopsy.benchmark.plan.families import Family, FamilyFile
from annotation_autopsy.benchmark.tools.fieldnames import FieldNameMap
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import ColumnName, FamilyId, MsgId, QcDirection
from annotation_autopsy.reference.reason_codes import parse_reason_codes

KIND = "candidate_file"
SCHEMA_VERSION = 1
FIT_ANSWER = {QcDirection.MISSED_ISSUE: "No", QcDirection.FALSE_FLAG: "Yes"}
TEXT_COLUMNS = ("conversation_context", "bot_response")


@dataclass(frozen=True)
class Conversation:
    conversation_id: str
    text: str
    codes: frozenset[str]


def _conversation_key(conversation_id: str) -> tuple[int, str]:
    return (int(conversation_id), conversation_id) if conversation_id.isdigit() else (10**12, conversation_id)


def conversations(table: pd.DataFrame) -> dict[str, Conversation]:
    """One entry per conversation: its text (context and response) and its parsed expert codes."""
    first = table.drop_duplicates("conversation_id")
    return {str(r.conversation_id): Conversation(str(r.conversation_id), f"{r.conversation_context}\n{r.bot_response}",
                                                 frozenset(parse_reason_codes(r.expert_reason_codes)))
            for r in first.itertuples(index=False)}


def fitting_counts(table: pd.DataFrame, family: Family, retained: frozenset[str], names: FieldNameMap) -> dict[str, int]:
    """Conversation -> number of retained raters whose recorded answer is exactly the one the direction needs."""
    if family.disputed_field not in table.columns or family.disputed_field not in names.mapping.internal_names():
        raise BenchmarkError(MsgId.DISPUTED_FIELD_UNKNOWN, family=FamilyId(family.family_id), column=_column(family.disputed_field))
    rows = table[table["rater_id"].isin(retained) & (table[family.disputed_field] == FIT_ANSWER[family.qc_direction])]
    return {str(k): int(v) for k, v in rows.groupby("conversation_id")["rater_id"].nunique().items()}


def _column(name: str) -> ColumnName:
    try:
        return ColumnName(name)
    except ValueError:
        return ColumnName("unnamed_column")


def _keyword_hits(text: str, keywords: Iterable[str]) -> bool:
    return any(re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", text, re.IGNORECASE) for k in keywords if k.strip())


def proposals(family: Family, conversation: Conversation, codes: Mapping[str, CodeLink]) -> list[str]:
    if not family.keywords and not family.expert_codes:
        return ["rater_answer_fit"]
    found = ["keyword"] if _keyword_hits(conversation.text, family.keywords) else []
    for code in family.expert_codes:
        if code in conversation.codes:
            link = codes.get(code)
            found.append(f"expert_code:{code} ({link.status if link else 'unmapped'})")
    return found


def find_candidates(table: pd.DataFrame, families: FamilyFile, retained: frozenset[str], codes: Mapping[str, CodeLink],
                    names: FieldNameMap, seed: int, allowed: frozenset[str]) -> dict[str, object]:
    """The candidate file content (without the input hashes, which the command adds).

    Only conversations in ``allowed``, the reserve of the Family_File's split, are proposed (Req 29).
    """
    by_id = conversations(table)
    entries = []
    for family in families.families:
        fits = fitting_counts(table, family, retained, names)
        chosen = []
        for conversation_id in sorted(fits, key=_conversation_key):
            if conversation_id not in allowed:
                continue
            proposed = proposals(family, by_id[conversation_id], codes)
            if proposed:
                chosen.append((conversation_id, proposed, fits[conversation_id]))
        random.Random(f"{seed}|{family.family_id}").shuffle(chosen)
        entries.append({
            "family_id": family.family_id,
            "disputed_field": names.to_original(family.disputed_field),
            "qc_direction": family.qc_direction.value,
            "candidates": [{"position": i, "conversation_id": cid, "proposed_by": proposed, "fitting_raters": n, "status": "unreviewed"}
                           for i, (cid, proposed, n) in enumerate(chosen, start=1)],
        })
    return {"schema_version": SCHEMA_VERSION, "kind": KIND, "seed": seed, "split": families.split.value, "families": entries}
