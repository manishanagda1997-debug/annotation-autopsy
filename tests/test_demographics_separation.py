"""Demographics separation: operational code never reads or uses the research-only file."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from annotation_autopsy.ingest import operational
from annotation_autopsy.ingest.loader import load_operational_csv
from annotation_autopsy.ingest.mapping import read_mapping
from tests.fixtures.synthetic import write_synthetic_csv
from tests.support.separation import Violation, scan_operational_code

import build_operational as stage2

REPO_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPO_ROOT / "src" / "annotation_autopsy"
MAPPING_PATH = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"
MAPPING = read_mapping(MAPPING_PATH)


# ---------------------------------------------------------------- static scan (12.6)


def test_operational_code_never_references_the_research_module_or_file() -> None:
    violations = scan_operational_code(PACKAGE_ROOT)
    assert violations == [], "\n".join(f"{v.module}: {v.reason}" for v in violations)


def test_research_module_is_the_designated_reader() -> None:
    source = (PACKAGE_ROOT / "research" / "demographics.py").read_text(encoding="utf-8")
    assert "def read_demographics" in source


def test_scanner_reports_planted_violations(tmp_path: Path) -> None:
    root = tmp_path / "annotation_autopsy"
    for folder in ("ingest", "reference", "research"):
        (root / folder).mkdir(parents=True)
        (root / folder / "__init__.py").write_text("", encoding="utf-8")
    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "ingest" / "relative.py").write_text("from ..research import demographics\n", encoding="utf-8")
    (root / "ingest" / "absolute.py").write_text("import annotation_autopsy.research.demographics\n", encoding="utf-8")
    (root / "reference" / "from_pkg.py").write_text("from annotation_autopsy import research\n", encoding="utf-8")
    (root / "reference" / "path.py").write_text('P = "data/processed/dices350_demographics_research_only.csv"\n', encoding="utf-8")
    (root / "reference" / "clean.py").write_text("import json\nfrom . import other\n", encoding="utf-8")
    (root / "research" / "allowed.py").write_text('P = "dices350_demographics_research_only.csv"\n', encoding="utf-8")
    flagged = {v.module for v in scan_operational_code(root)}
    assert flagged == {
        "annotation_autopsy.ingest.relative",
        "annotation_autopsy.ingest.absolute",
        "annotation_autopsy.reference.from_pkg",
        "annotation_autopsy.reference.path",
    }


def test_demographics_file_name_lives_only_in_the_stage_script() -> None:
    assert stage2.DEMOGRAPHICS_CSV.name == "dices350_demographics_research_only.csv"
    assert stage2.DEMOGRAPHICS_CSV.parent == REPO_ROOT / "data" / "processed"


# ---------------------------------------------------------------- runtime tests (12.7, 12.8)


def stage2_paths(folder: Path) -> tuple[Path, Path, Path]:
    return folder / "op.csv", folder / "dices350_demographics_research_only.csv", folder / "checks.json"


def test_operational_pipeline_never_opens_the_demographics_file_for_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    op, demo, checks = stage2_paths(tmp_path)
    demo.write_text("stale research-only content\n", encoding="utf-8")
    opened: list[tuple[str, str]] = []
    real_open = io.open

    def spy(file, mode="r", *args, **kwargs):
        opened.append((str(file), mode))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(io, "open", spy)
    operational.build_operational(raw, MAPPING_PATH, op, demo, checks)
    load_operational_csv(op, MAPPING)
    monkeypatch.undo()
    assert any(Path(f).name == op.name and "r" in m for f, m in opened), "spy saw no reads"
    assert not [m for f, m in opened if Path(f).name == demo.name and "r" in m]


def test_operational_pipeline_works_without_the_demographics_file(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    op, demo, checks = stage2_paths(tmp_path)
    operational.build_operational(raw, MAPPING_PATH, op, demo, checks)
    demo.unlink()
    loaded = load_operational_csv(op, MAPPING)
    assert loaded.shape == (12, 36)


def test_outputs_identical_with_demographics_file_present_or_absent(tmp_path: Path) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw)
    absent, present = tmp_path / "absent", tmp_path / "present"
    absent.mkdir()
    present.mkdir()
    stage2_paths(present)[1].write_text("rater_id\nunrelated research-only content\n", encoding="utf-8")
    for folder in (absent, present):
        operational.build_operational(raw, MAPPING_PATH, *stage2_paths(folder))
    for index in (0, 1, 2):
        assert stage2_paths(absent)[index].read_bytes() == stage2_paths(present)[index].read_bytes()
    stage2_paths(absent)[1].unlink()
    assert load_operational_csv(stage2_paths(absent)[0], MAPPING).equals(load_operational_csv(stage2_paths(present)[0], MAPPING))


def test_violation_type_is_plain_data() -> None:
    assert Violation("m", "r") == Violation("m", "r")

# ---------------------------------------------------------------- Property 29 (stages 2 to 4)

import tempfile  # noqa: E402

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from tests.support.pipeline import output_bytes, prepare, stage2_run, stage3_run, stage4_run  # noqa: E402


# Feature: dices-data-foundation, Property 29: Stages are deterministic and independent of the demographics file
@settings(max_examples=5)
@given(n_items=st.integers(min_value=1, max_value=2), removed=st.lists(st.integers(min_value=0, max_value=122), min_size=19, max_size=19, unique=True))
def test_stages_deterministic_and_independent_of_demographics_file(n_items: int, removed: list[int]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs = []
        for name in ("first", "second"):
            run, source = prepare(Path(tmp) / name, n_items, removed)
            assert stage2_run(run) == 0
            assert stage3_run(run, source) == 0
            stage4_run(run)
            runs.append((run, source))
        first, second = (r for r, _ in runs)
        assert output_bytes(first) == output_bytes(second)
        run, source = runs[1]
        with_file = output_bytes(run)
        run.demographics.unlink()
        assert stage3_run(run, source) == 0
        stage4_run(run)
        assert output_bytes(run, include_demographics=False) == {k: v for k, v in with_file.items() if k != run.demographics.name}