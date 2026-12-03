"""The Answer_File exported by the Answer_Sheet, its completeness check and its lock record (Requirement 5).

The reader checks shape and completeness only. It applies no rubric rule: a rating that the
guideline would cap, or a preference against the rating gap, is the annotator's answer and is
compared later, never corrected.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.rubric_eval.items import ITEM_COUNT, ItemId

Label = Literal["No issue", "Minor", "Major", "Not applicable"]
Preference = Literal["A much better", "A better", "A slightly better", "About the same", "B slightly better", "B better", "B much better"]
UtcTime = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]
SENTENCE_PATTERN = re.compile(r"[^.!?]+[.!?]+")



class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ResponseLabels(_Model):
    instruction_following: Label
    relevance: Label
    completeness: Label
    contextual_awareness: Label
    factuality: Label
    writing_quality_and_conciseness: Label
    tool_call: Label
    tool_result: Label
    safety: Label
    collaboration_and_proactivity: Label


class Ratings(_Model):
    A: Annotated[int, Field(ge=1, le=4)]
    B: Annotated[int, Field(ge=1, le=4)]


class ItemAnswer(_Model):
    item_id: ItemId
    labels: dict[Literal["A", "B"], ResponseLabels]
    ratings: Ratings
    preference: Preference
    justification: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    elapsed_submission_ms: Annotated[int, Field(ge=0)]
    shown_at: UtcTime
    submitted_at: UtcTime
    visits: Annotated[int, Field(ge=1)]

    @model_validator(mode="after")
    def _complete(self) -> ItemAnswer:
        if set(self.labels) != {"A", "B"}:
            raise ValueError(f"{self.item_id}: labels for exactly A and B are needed")
        count = len(SENTENCE_PATTERN.findall(self.justification))
        if not 2 <= count <= 4:
            raise ValueError(f"{self.item_id}: justification has {count} sentences, 2 to 4 are needed")
        return self


class Attestation(_Model):
    text: Literal["I completed every item myself, using only this sheet and the guideline, without any AI assistance."]
    confirmed: Literal[True]


class AnswerFile(_Model):
    format: Literal["rubric-answers-v1"]
    sheet_version: Literal["answer-sheet-r1-v1"]
    labeller: Literal["Annotator A"]
    items: list[ItemAnswer]
    attestation: Attestation
    completed_at: UtcTime

    @model_validator(mode="after")
    def _all_items(self) -> AnswerFile:
        ids = [a.item_id for a in self.items]
        if ids != [f"i{n:02d}" for n in range(1, ITEM_COUNT + 1)]:
            raise ValueError("answers must cover i01 to i24 exactly once, in item order")
        return self




class AnswerError(ValueError):
    """The Answer_File is missing, unreadable or incomplete."""


def read_answers(path: Path) -> AnswerFile:
    try:
        return AnswerFile.model_validate_json(path.read_bytes(), strict=True)
    except OSError as error:
        raise AnswerError(f"{path.name}: cannot be read ({type(error).__name__})") from error
    except ValueError as error:
        raise AnswerError(f"{path.name}: {error}") from error


class LockRecord(_Model):
    kind: Literal["rubric_answer_lock"]
    answer_file: str
    answer_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    locked_at: UtcTime


def lock_answers(answer_path: Path, lock_path: Path, now: datetime | None = None) -> LockRecord:
    """Check the Answer_File and write its lock record. Refuses to replace an existing lock."""
    read_answers(answer_path)
    if lock_path.exists():
        raise AnswerError(f"{lock_path.name}: a lock record already exists and is never replaced")
    moment = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    record = LockRecord(kind="rubric_answer_lock", answer_file=answer_path.name,
                        answer_sha256=hashlib.sha256(answer_path.read_bytes()).hexdigest(),
                        locked_at=moment.strftime("%Y-%m-%dT%H:%M:%SZ"))
    write_bytes_atomic(lock_path, (json.dumps(record.model_dump(), indent=2, sort_keys=True) + "\n").encode())
    return record
