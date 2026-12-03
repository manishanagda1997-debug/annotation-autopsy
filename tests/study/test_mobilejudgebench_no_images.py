"""R23.29 static scan of the complete MobileJudgeBench pipeline."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Iterable

import pytest

ROOT = Path(__file__).resolve().parents[2]

MJB_PIPELINE_FILES = (
    "src/annotation_autopsy/ingest/study/archives.py",
    "src/annotation_autopsy/ingest/study/download.py",
    "src/annotation_autopsy/ingest/study/pinning.py",
    "src/annotation_autopsy/ingest/study/snapshot.py",
    "src/annotation_autopsy/ingest/study/licence.py",
    "src/annotation_autopsy/ingest/study/paths.py",
    "src/annotation_autopsy/ingest/study/docs.py",
    "src/annotation_autopsy/ingest/study/classes.py",
    "src/annotation_autopsy/ingest/study/field_mapping.py",
    "src/annotation_autopsy/ingest/study/worker_ids.py",
    "src/annotation_autopsy/ingest/study/tabular.py",
    "src/annotation_autopsy/ingest/study/tables.py",
    "src/annotation_autopsy/ingest/study/timing.py",
    "src/annotation_autopsy/ingest/study/loader.py",
    "src/annotation_autopsy/ingest/study/mobilejudgebench.py",
    "src/annotation_autopsy/ingest/study/mobilejudgebench_sampling.py",
    "src/annotation_autopsy/ingest/study/mobilejudgebench_pipeline.py",
    "src/annotation_autopsy/ingest/study/sampling.py",
    "src/annotation_autopsy/ingest/study/records.py",
    "src/annotation_autopsy/ingest/study/guard.py",
    "src/annotation_autopsy/ingest/study/generation.py",
    "src/annotation_autopsy/ingest/study/model_input.py",
    "src/annotation_autopsy/ingest/study/identity.py",
    "src/annotation_autopsy/ingest/study/evidence.py",
    "src/annotation_autopsy/ingest/study/publish.py",
    "src/annotation_autopsy/ingest/study/checks/base.py",
    "src/annotation_autopsy/ingest/study/checks/generic.py",
    "src/annotation_autopsy/ingest/study/checks/catalogue.py",
    "src/annotation_autopsy/ingest/study/checks/mobilejudgebench.py",
    "scripts/fetch_study.py",
    "scripts/pin_study.py",
    "scripts/download_study.py",
    "scripts/load_study.py",
    "scripts/record_mobilejudgebench_exclusions.py",
    "scripts/record_mobilejudgebench_archive_sample.py",
    "scripts/validate_study.py",
    "scripts/sample_study.py",
    "scripts/sample_study_workers.py",
    "scripts/split_study.py",
    "scripts/verify_study_generation.py",
    "tests/fixtures/study_mobilejudgebench.py",
    "tests/fixtures/study_synthetic.py",
    "tests/support/study_mapping.py",
    "tests/study/test_mobilejudgebench.py",
    "tests/study/test_mobilejudgebench_sampling.py",
    "tests/study/test_mobilejudgebench_pipeline.py",
    "tests/study/test_dataset_records.py",
    "tests/study/test_real_mobilejudgebench.py",
    "tests/study/test_archives.py",
    "tests/study/test_model_input.py",
)

IMAGE_LIBRARIES = ("PIL", "cv2", "imageio", "skimage", "pytesseract", "wand", "pyvips", "easyocr")
IMAGE_OPERATIONS = ("imread", "imdecode", "resize", "thumbnail", "image_to_string", "readtext")


def _terminal_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def image_problems(source: str) -> list[str]:
    """Return import, call or attribute names prohibited by R23.28."""
    tree = ast.parse(source)
    problems: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports = [node.module or ""]
        else:
            imports = []
        for name in imports:
            for library in IMAGE_LIBRARIES:
                if name == library or name.startswith(library + "."):
                    problems.add(f"image-library import {library}")
        if isinstance(node, ast.Call):
            name = _terminal_name(node.func)
            if name in IMAGE_OPERATIONS:
                problems.add(f"image operation {name}")
        if isinstance(node, ast.Attribute) and node.attr in IMAGE_OPERATIONS:
            problems.add(f"image operation {node.attr}")
    return sorted(problems)


def _scan(paths: Iterable[str], root: Path = ROOT) -> dict[str, list[str]]:
    findings: dict[str, list[str]] = {}
    for relative in paths:
        source = (root / relative).read_text(encoding="utf-8")
        problems = image_problems(source)
        if problems:
            findings[relative] = problems
    return findings


def test_pipeline_file_list_is_unique_and_every_path_exists() -> None:
    assert len(MJB_PIPELINE_FILES) == len(set(MJB_PIPELINE_FILES)), "MJB_PIPELINE_FILES has duplicate paths"
    missing = [path for path in MJB_PIPELINE_FILES if not (ROOT / path).is_file()]
    assert not missing, f"MJB_PIPELINE_FILES contains {len(missing)} missing paths"


def test_mobilejudgebench_pipeline_imports_no_image_library_or_operation() -> None:
    findings = _scan(MJB_PIPELINE_FILES)
    assert not findings, f"image-library or image-operation findings: {findings}"


@pytest.mark.parametrize(
    "source",
    (
        "import PIL.Image\n",
        "from cv2 import resize\n",
        "image = frame.resize((10, 10))\n",
        "text = reader.readtext(image)\n",
        "image.thumbnail((10, 10))\n",
    ),
)
def test_synthetic_source_with_image_use_is_rejected(source: str) -> None:
    assert image_problems(source)


@pytest.mark.parametrize(
    "source",
    (
        'LIBRARIES = ("PIL", "cv2")\n',
        "from tarfile import open as open_archive\n",
        "result = checksum_index.readtext_count\n",
    ),
)
def test_text_and_non_image_names_are_not_image_operations(source: str) -> None:
    assert image_problems(source) == []
