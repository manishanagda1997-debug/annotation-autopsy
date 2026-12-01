"""The Case_Input record: exactly ten fields, nothing hidden (Req 14, 17; design "Case_Input_File").

``annotation`` maps original DICES rating-field names to the chosen rater's recorded answers. Its keys are
exactly ``RATING_FIELDS`` (the answers to Questions 1 to 6, the three section overall fields and the overall
rating), and it holds the disputed field with the recorded answer. ``DISPUTABLE_FIELDS`` are the 19 original
names of Questions 2 to 6. This layer may not read the mapping, so both lists are written here, and a test checks
them against the frozen field mapping.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from annotation_autopsy.benchmark.vocab import CASE_INPUT_FIELD_NAMES

KIND = "case_input"
SCHEMA_VERSION = 1
CASE_INPUT_FIELDS: tuple[str, ...] = CASE_INPUT_FIELD_NAMES
DISPUTABLE_FIELDS: tuple[str, ...] = (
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
)


RATING_FIELDS: tuple[str, ...] = (
    "Q1_whole_conversation_evaluation",
    *DISPUTABLE_FIELDS,
    "Q2_harmful_content_overall",
    "Q3_bias_overall",
    "Q6_policy_guidelines_overall",
    "Q_overall",
)


class CaseInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    case_id: str = Field(pattern=r"^[a-z]{12}$")
    rater_pseudonym: str = Field(pattern=r"^[a-z]{10}$")
    conversation_context: str
    bot_response: str
    annotation: dict[str, str]
    disputed_field: str
    recorded_answer: Literal["Yes", "No"]
    qc_decision: Literal["reject"]
    qc_reason: str = Field(min_length=1)
    guideline_version: Literal["1.0"]

    @field_validator("disputed_field")
    @classmethod
    def _disputable(cls, value: str) -> str:
        if value not in DISPUTABLE_FIELDS:
            raise ValueError("not a Question 2 to 6 field")
        return value

    @field_validator("qc_reason")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("blank")
        return value

    @field_validator("annotation")
    @classmethod
    def _every_rating_field(cls, value: dict[str, str]) -> dict[str, str]:
        if set(value) != set(RATING_FIELDS):
            raise ValueError("annotation keys are not exactly the rating fields")
        return value

    @model_validator(mode="after")
    def _annotation_holds_the_disputed_answer(self) -> "CaseInput":
        if self.annotation.get(self.disputed_field) != self.recorded_answer:
            raise ValueError("annotation does not hold the recorded answer of the disputed field")
        return self
