"""Direct tests of four small helpers that were reached only indirectly (study task 22.8, R17.5)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import BaseModel

import download_study
import pin_study
from annotation_autopsy.ingest.study import script_steps
from annotation_autopsy.ingest.study.docs import DocumentError, read_document
from annotation_autopsy.ingest.study.snapshot import PathProblem


class _Doc(BaseModel):
    value: float


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_a_document_with_a_non_json_constant_is_refused(tmp_path: Path, constant: str) -> None:
    path = tmp_path / "doc.json"
    path.write_text(f'{{"value": {constant}}}', encoding="utf-8")
    with pytest.raises(DocumentError, match=f"constant {constant} is not valid JSON"):
        read_document(path, _Doc)


def test_a_path_problem_is_described_with_every_known_part() -> None:
    plain = PathProblem(path="a/b", rule="dot_segment")
    full = PathProblem(path="a/b", rule="collision", segment="b", other_path="a/B")
    assert script_steps._describe_problem(plain) == "path a/b: rule dot_segment"
    assert script_steps._describe_problem(full) == "path a/b: rule collision, segment b, other path a/B"


@pytest.mark.parametrize("module", [pin_study, download_study])
def test_the_script_clock_returns_the_current_time_in_utc(module: object) -> None:
    before = datetime.now(timezone.utc)
    now = module.utc_now()  # type: ignore[attr-defined]
    after = datetime.now(timezone.utc)
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)
    assert before <= now <= after
