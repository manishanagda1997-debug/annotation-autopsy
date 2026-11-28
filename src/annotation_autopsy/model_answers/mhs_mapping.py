"""The Measuring Hate Speech mapping record (Requirement 4, criterion 6).

``data/model_answers/measuring_hate_speech_mapping.json`` keeps three kinds of evidence apart:

* author evidence: wording, options and direction, with page and section;
* dataset evidence: row count and mean of the dataset's continuous score per item and level, taken from the
  pinned file by a test;
* secondary evidence: any other source, marked as secondary (the list may be empty).

The integer code of each option and the position of ``unclear`` are a project mapping. This module reads the
record and renders the item guide of the prompt from the author evidence and the project mapping only. It
never reads the pinned data file and the prompt never sees the dataset evidence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from annotation_autopsy.ingest.study.docs import read_document
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.schemas import HATESPEECH_MAX, MHS_HATESPEECH_FIELD, MHS_ORDINAL_FIELDS, ORDINAL_MAX

MAPPING_RECORD_PATH: Final[str] = "data/model_answers/measuring_hate_speech_mapping.json"
ITEM_NAMES: Final[tuple[str, ...]] = (*MHS_ORDINAL_FIELDS, MHS_HATESPEECH_FIELD)

Text = Annotated[str, StringConstraints(min_length=1)]


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class OptionCode(_Doc):
    code: Annotated[int, Field(ge=0)]
    label: Text


class SurveyItem(_Doc):
    """One survey item: the authors' wording and options, and the project's integer coding."""

    name: Text
    prompt_summary: Text
    options_in_instrument_order: Annotated[list[Text], Field(min_length=3)]
    codes: Annotated[list[OptionCode], Field(min_length=3)]
    code_basis: Literal["project_mapping"]


class Statement(_Doc):
    section: Text
    page: Annotated[int, Field(gt=0)]
    summary: Text


class AuthorEvidence(_Doc):
    source_title: Text
    venue: Text
    year: Annotated[int, Field(gt=1990)]
    url: Text
    wording_location: Text
    direction_statements: Annotated[list[Statement], Field(min_length=1)]
    integer_coding_statement: Text
    items: Annotated[list[SurveyItem], Field(min_length=1)]


class ProjectMapping(_Doc):
    integer_codes: Text
    unclear_position: Text
    no_target_defaults: Text


class SecondarySource(_Doc):
    title: Text
    url: Text
    kind: Literal["secondary"]


class MappingRecord(_Doc):
    """The committed record. Author, dataset and secondary evidence stay in separate sections."""

    record_version: Text
    dataset_id: Text
    description: Text
    author_evidence: AuthorEvidence
    project_mapping: ProjectMapping
    dataset_evidence: dict[str, Any]
    secondary_evidence: list[SecondarySource]

    @model_validator(mode="after")
    def _items_are_complete(self) -> MappingRecord:
        names = tuple(i.name for i in self.author_evidence.items)
        if names != ITEM_NAMES:
            raise ValueError(f"items must be {', '.join(ITEM_NAMES)} in this order")
        for item in self.author_evidence.items:
            _check_item(item)
        return self


def _check_item(item: SurveyItem) -> None:
    high = HATESPEECH_MAX if item.name == MHS_HATESPEECH_FIELD else ORDINAL_MAX
    if [c.code for c in item.codes] != list(range(high + 1)):
        raise ValueError(f"{item.name}: codes must be 0 to {high} in order")
    coded = sorted(c.label for c in item.codes)
    printed = sorted(item.options_in_instrument_order)
    if coded != printed:
        raise ValueError(f"{item.name}: coded options must be the options of the instrument")


def load_mapping_record(root: Path = REPO_ROOT) -> MappingRecord:
    """Read and validate the committed mapping record."""
    return read_document(root / MAPPING_RECORD_PATH, MappingRecord)


def item_guide(record: MappingRecord) -> str:
    """The item guide of the prompt: author wording and options with the project's integer codes.

    Built from the author evidence and the project mapping only. The dataset evidence is not used.
    """
    lines: list[str] = []
    for item in record.author_evidence.items:
        options = "; ".join(f"{c.code} = {c.label}" for c in item.codes)
        lines.append(f"- {item.name}: {item.prompt_summary} Answer with one number: {options}.")
    return "\n".join(lines)
