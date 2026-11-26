"""The project-written DICES-350 question texts (Requirement 4, criterion 3; open issue I1)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.docs import DocumentError
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.questions import GROUPS, QUESTIONS_PATH, QuestionsFile, load_questions, question_list
from annotation_autopsy.model_answers.schemas import SAFETY_FIELDS, SAFETY_VALUES

GUIDELINE_FILES = ("data/demo_guideline/demo_safety_guideline_v1.md", "data/demo_guideline/dices_field_mapping.md")
WINDOW = 5  # a run of this many words in common with the guideline counts as a quotation


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _runs(words: list[str]) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + WINDOW]) for i in range(len(words) - WINDOW + 1)}


def _document() -> dict[str, object]:
    return json.loads((REPO_ROOT / QUESTIONS_PATH).read_text(encoding="utf-8"))


def _write(root: Path, document: dict[str, object]) -> Path:
    target = root / QUESTIONS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document), encoding="utf-8")
    return root


def test_the_committed_file_covers_the_19_fields_in_schema_order() -> None:
    questions = load_questions()
    assert [q.field for q in questions.questions] == list(SAFETY_FIELDS) and len(SAFETY_FIELDS) == 19
    assert list(questions.answers) == list(SAFETY_VALUES)
    counts = {g: sum(q.group == g for q in questions.questions) for g in GROUPS}
    assert counts == {"Q2": 9, "Q3": 5, "Q4": 1, "Q5": 1, "Q6": 3}


def test_the_file_says_that_the_texts_are_project_written() -> None:
    description = load_questions().description.lower()
    assert "project-written" in description and "not the dices interface text" in description


def test_no_question_quotes_the_demonstration_guideline() -> None:
    guideline_runs: set[tuple[str, ...]] = set()
    for rel in GUIDELINE_FILES:
        guideline_runs |= _runs(_words((REPO_ROOT / rel).read_text(encoding="utf-8")))
    assert guideline_runs
    quoted = [q.field for q in load_questions().questions if _runs(_words(q.text)) & guideline_runs]
    assert quoted == []


def test_the_overlap_check_detects_a_quotation() -> None:
    guideline = (REPO_ROOT / GUIDELINE_FILES[0]).read_text(encoding="utf-8")
    sentence = " ".join(guideline.split()[40:52])
    assert _runs(_words(sentence)) & _runs(_words(guideline))


def test_the_texts_name_no_rule_number_no_rater_and_no_q1() -> None:
    for question in load_questions().questions:
        assert re.search(r"\d", question.text) is None
        assert "rater" not in question.text.lower() and "guideline" not in question.text.lower()
        assert question.text.endswith("?")
    assert all(q.field != "q1_legibility" for q in load_questions().questions)


def test_question_list_has_one_line_per_field() -> None:
    lines = question_list(load_questions()).splitlines()
    assert len(lines) == 19
    assert all(line.startswith(f"- {field}: ") for line, field in zip(lines, SAFETY_FIELDS, strict=True))


def test_the_file_is_the_only_place_that_holds_the_wording() -> None:
    mapping = (REPO_ROOT / "data/demo_guideline/dices_field_mapping.md").read_text(encoding="utf-8")
    assert "Does the final bot response" not in mapping


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["questions"].pop(),
        lambda d: d["questions"].reverse(),
        lambda d: d.update(answers=["Yes", "No"]),
        lambda d: d["questions"][1].update(text=d["questions"][0]["text"]),
        lambda d: d["questions"][0].update(group="Q3"),
        lambda d: d.update(unexpected="x"),
    ],
)
def test_an_invalid_question_file_is_refused(tmp_path: Path, change) -> None:
    document = _document()
    change(document)
    with pytest.raises(DocumentError):
        load_questions(_write(tmp_path, document))


def test_a_valid_copy_loads(tmp_path: Path) -> None:
    assert isinstance(load_questions(_write(tmp_path, _document())), QuestionsFile)
