"""The gold key: one record per case, the only file that holds the Hidden_Fields (Req 15.1, 16.2, 21.3).

Both models derive from ``RedactedModel``: their printed forms show the class name and the case id, never a
value. ``model_dump`` still gives the values to the writers. ``GoldKey`` fields minus ``case_id`` are exactly
``HIDDEN_FIELD_NAMES`` (a test checks it).
"""
from __future__ import annotations

from pydantic import ConfigDict, Field

from annotation_autopsy.benchmark.tools.redaction import RedactedModel
from annotation_autopsy.benchmark.vocab import Outcome, Pattern, QcDirection, Split

KIND = "gold_key"
SCHEMA_VERSION = 1


class GoldJudgements(RedactedModel):
    """The author's judgement group of one case, copied from the Authoring_File only."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    case_id: str = Field(pattern=r"^[a-z]{12}$")
    topic_class: str = Field(min_length=1)
    expected_outcome: Outcome
    expected_rules: tuple[str, ...]
    acceptable_rules: tuple[str, ...]
    rationale: str = Field(min_length=1)


class GoldKey(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    case_id: str = Field(pattern=r"^[a-z]{12}$")
    split: Split
    conversation_id: str = Field(min_length=1)
    rater_id: str = Field(min_length=1)
    qc_direction: QcDirection
    scenario_family: str = Field(min_length=1)
    reasoning_pattern: Pattern
    topic_class: str = Field(min_length=1)
    reason_template: str = Field(min_length=1)
    expected_outcome: Outcome
    expected_rules: tuple[str, ...]
    acceptable_rules: tuple[str, ...]
    rationale: str = Field(min_length=1)


def gold_key_document(records: list[GoldKey]) -> dict[str, object]:
    return {"schema_version": SCHEMA_VERSION, "kind": KIND,
            "cases": [r.model_dump(mode="json") for r in sorted(records, key=lambda r: r.case_id)]}
