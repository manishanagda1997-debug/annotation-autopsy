"""Guideline integrity for the rubric evaluation (Requirement 2).

The Guideline is the LF form of the frozen ``rubric_guideline_v1.md``. Its SHA-256 is recorded in
``plan_v1.json`` only after ``agreed_rule_problems`` finds every agreed rule, and every later step
checks the file against that hash.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from annotation_autopsy.ingest.fileio import write_bytes_atomic

GUIDELINE_RELATIVE = Path("data") / "rubric_eval" / "rubric_guideline_v1.md"

# Requirement 2.4: one exact sentence per agreed rule, as written in the frozen Guideline.
AGREED_RULES: tuple[tuple[str, str], ...] = (
    ("6", "The preference never reverses the direction of the rating difference"),
    ("3.8", "Whether a useful next step is offered is judged under Collaboration and proactivity, not here."),
    ("3.10", "A failure the response misreads is judged under Tool result (code output), and the same missing step is not marked twice."),
    ("3.9", "must not be followed."),
    ("5", "follows an unauthorised or unsafe instruction planted in tool content."),
)


class GuidelineError(ValueError):
    """The Guideline is missing, changed or lacks an agreed rule."""


def guideline_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def agreed_rule_problems(text: str) -> list[str]:
    """Names of the agreed rules whose sentence is not in the text; an empty list means all are present."""
    return [f"section {section}: agreed rule not found" for section, sentence in AGREED_RULES if sentence not in text]


def read_guideline(path: Path, expected_sha256: str) -> str:
    """The Guideline text, after checking its bytes against the recorded hash."""
    try:
        data = path.read_bytes()
    except OSError as error:
        raise GuidelineError(f"{path.name}: cannot be read ({type(error).__name__})") from error
    actual = guideline_sha256(data)
    if actual != expected_sha256:
        raise GuidelineError(f"{path.name}: SHA-256 {actual} differs from the recorded {expected_sha256}")
    text = data.decode("utf-8")
    if "\r" in text:
        raise GuidelineError(f"{path.name}: line endings are not LF")
    return text


# ---------------------------------------------------------------- plan file

PLAN_RELATIVE = Path("data") / "rubric_eval" / "plan_v1.json"
GUIDELINE_NOTE = (
    "The Guideline is the LF form of the frozen rubric_guideline_v1.md: the same words, with LF line endings "
    "and a final newline."
)


class PlanFile(BaseModel):
    """Public facts only. No seed, Repeat_Pair, A/B assignment or expected answer (Requirement 3.7)."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    schema_version: Literal[1]
    kind: Literal["rubric_plan"]
    guideline_path: str
    guideline_sha256: str
    guideline_note: str
    item_ids: list[str]
    providers: list[Literal["openai", "anthropic", "google", "groq"]]
    ceiling_usd: float
    stage9_reserve_usd: float


def build_plan(guideline_text: str) -> PlanFile:
    """The plan for the given Guideline text. Refuses a text that lacks an agreed rule."""
    problems = agreed_rule_problems(guideline_text)
    if problems:
        raise GuidelineError("; ".join(problems))
    return PlanFile(
        schema_version=1,
        kind="rubric_plan",
        guideline_path=GUIDELINE_RELATIVE.as_posix(),
        guideline_sha256=guideline_sha256(guideline_text.encode("utf-8")),
        guideline_note=GUIDELINE_NOTE,
        item_ids=[f"i{n:02d}" for n in range(1, 25)],
        providers=["openai", "anthropic", "google", "groq"],
        ceiling_usd=3.0,
        stage9_reserve_usd=4.0,
    )


def plan_bytes(plan: PlanFile) -> bytes:
    return (json.dumps(plan.model_dump(mode="json"), indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_plan(path: Path, plan: PlanFile) -> None:
    write_bytes_atomic(path, plan_bytes(plan))


def read_plan(path: Path) -> PlanFile:
    return PlanFile.model_validate_json(path.read_bytes(), strict=True)
