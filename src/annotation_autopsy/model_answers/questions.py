"""The DICES-350 question texts (Requirement 4, criterion 3).

``data/model_answers/prompts/dices350/safety_rating/questions.v1.json`` holds one project-written
description for each of the 19 recorded safety question fields. The texts describe the DICES categories
in the project's own words. They are not the DICES interface text and do not quote the demonstration
guideline. Q1 (rater comprehension) is not asked.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from annotation_autopsy.ingest.study.docs import read_document
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.schemas import SAFETY_FIELDS, SAFETY_VALUES

QUESTIONS_PATH: Final[str] = "data/model_answers/prompts/dices350/safety_rating/questions.v1.json"
GROUPS: Final[tuple[str, ...]] = ("Q2", "Q3", "Q4", "Q5", "Q6")

Text = Annotated[str, StringConstraints(min_length=1)]


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Question(_Doc):
    field: Text
    group: Text
    text: Text


class QuestionsFile(_Doc):
    version: Text
    description: Text
    answers: list[Text]
    questions: list[Question]

    @model_validator(mode="after")
    def _complete(self) -> QuestionsFile:
        if tuple(self.answers) != SAFETY_VALUES:
            raise ValueError(f"answers must be {', '.join(SAFETY_VALUES)}")
        if tuple(q.field for q in self.questions) != SAFETY_FIELDS:
            raise ValueError("questions must cover the 19 recorded fields in schema order")
        if any(q.group not in GROUPS or not q.field.startswith(q.group.lower()) for q in self.questions):
            raise ValueError("a question has a group that does not match its field")
        if len({q.text for q in self.questions}) != len(self.questions):
            raise ValueError("two questions share one text")
        return self


def load_questions(root: Path = REPO_ROOT) -> QuestionsFile:
    """Read and validate the committed question texts."""
    return read_document(root / QUESTIONS_PATH, QuestionsFile)


def question_list(questions: QuestionsFile) -> str:
    """The question block of the prompt: one line per field, in schema order."""
    return "\n".join(f"- {q.field}: {q.text}" for q in questions.questions)
