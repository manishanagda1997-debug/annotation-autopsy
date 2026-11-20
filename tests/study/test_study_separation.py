"""Study separation scan (design D8, C14).

This is a code-reference scan, not runtime access control: it finds names and
imports written in source and cannot see a path built at run time.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support import separation
from tests.support.separation import scan_operational_code
from tests.support.study_scans import scan_study_separation

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = REPO_ROOT / "src" / "annotation_autopsy"


def make_root(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "annotation_autopsy"
    for folder in ("ingest", "research"):
        (root / folder).mkdir(parents=True)
        (root / folder / "__init__.py").write_text("", encoding="utf-8")
    (root / "__init__.py").write_text("", encoding="utf-8")
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    return root


def flagged(root: Path) -> set[str]:
    return {v.module for v in scan_study_separation(root)}


def test_bare_research_only_value_is_not_flagged_by_either_scan(tmp_path: Path) -> None:
    root = make_root(tmp_path, {"ingest/classes_like.py": 'FIELD_CLASSES = ("shared", "linked", "research_only", "dropped")\n'})
    assert scan_study_separation(root) == []
    assert scan_operational_code(root) == []


@pytest.mark.parametrize(
    "content",
    [
        'P = "x_attributes_research_only.csv"\n',
        'P = "data/processed/dices350_demographics_research_only.csv"\n',
        "from x import read_study_attributes\n",
        "from annotation_autopsy.research import study_attributes\n",
        "import annotation_autopsy.research.study_attributes\n",
        "from annotation_autopsy.research.study_attributes import read_study_attributes\n",
        "from somewhere import study_attributes\n",
        "def read_demographics(): ...\n",
        "import annotation_autopsy.research.demographics\n",
        "import annotation_autopsy.research\n",
        "from annotation_autopsy import research\n",
        "from ..research import demographics\n",
        "from .. import research\n",
        'P = "other_research_only.csv"\n',
    ],
)
def test_study_scan_flags_planted_operational_module(tmp_path: Path, content: str) -> None:
    root = make_root(tmp_path, {"ingest/planted.py": content})
    assert flagged(root) == {"annotation_autopsy.ingest.planted"}
    assert all(v.reason for v in scan_study_separation(root))


def test_same_content_inside_research_package_is_not_flagged(tmp_path: Path) -> None:
    content = (
        'P = "x_attributes_research_only.csv"\n'
        "from annotation_autopsy.research import study_attributes\n"
        "def read_study_attributes(): ...\n"
        "def read_demographics(): ...\n"
    )
    root = make_root(tmp_path, {"research/allowed.py": content})
    assert scan_study_separation(root) == []


def test_study_scan_finds_no_violation_in_real_source() -> None:
    violations = scan_study_separation(PACKAGE_ROOT)
    assert violations == [], "\n".join(f"{v.module}: {v.reason}" for v in violations)


def test_dices_scan_narrowing_keeps_file_names_and_drops_bare_word(tmp_path: Path) -> None:
    assert "research_only.csv" in separation.FORBIDDEN_TEXT
    assert "research_only" not in separation.FORBIDDEN_TEXT
    root = make_root(tmp_path, {"ingest/path.py": 'P = "data/processed/dices350_demographics_research_only.csv"\n'})
    assert {v.module for v in scan_operational_code(root)} == {"annotation_autopsy.ingest.path"}
