"""Real_Data_Tests: need the verified raw DICES files in data/raw/.

Skipped only when data/raw/ does not exist. If the folder exists and a file is
missing, these tests fail.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import download_dices as dl
from annotation_autopsy.ingest.header import read_header_line
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.sources import ALL_SOURCES, CSV_SOURCE, SourceFile
from tests.fixtures.synthetic import REAL_HEADER_ORDER

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"

pytestmark = pytest.mark.real_data


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda s: s.name)
def test_raw_file_matches_pinned_size_and_hash(source: SourceFile) -> None:
    size, sha = dl.sha256_and_size(RAW_DIR / source.name)
    assert size == source.size
    assert sha == source.sha256


@pytest.mark.parametrize("source", ALL_SOURCES, ids=lambda s: s.name)
def test_provenance_record_verifies(source: SourceFile) -> None:
    record = dl.read_provenance(dl.provenance_path(RAW_DIR, source))
    assert record is not None, f"provenance record missing or malformed for {source.name}"
    dl.verify_provenance(record, source)
    assert record.retrieved_at_utc is not None

def test_real_header_matches_fixture_order_and_mapping() -> None:
    header = read_header_line(RAW_DIR / CSV_SOURCE.name)
    assert tuple(header) == REAL_HEADER_ORDER
    mapping = read_mapping(REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md")
    assert sorted(header) == sorted(mapping.csv_names())
    assert len(header) == 41

# ---------------------------------------------------------------- task 20.4: the real pipeline in a temporary folder

import hashlib  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402

import build_cohorts as stage3  # noqa: E402
import build_operational as stage2  # noqa: E402
import validate_dices as stage4  # noqa: E402
from annotation_autopsy.ingest.checks.expert import (  # noqa: E402
    check_reason_code_format,
    check_reason_codes_for_unsafe,
    check_reason_empty_for_safe,
)
from annotation_autopsy.ingest.loader import load_operational_csv, load_raw_csv  # noqa: E402
from annotation_autopsy.ingest.sources import README_SOURCE  # noqa: E402
from annotation_autopsy.reference.cohorts import extract_removed_raters, read_cohort_file  # noqa: E402
from annotation_autopsy.research.demographics import read_demographics  # noqa: E402
from tests.support.pipeline import FAKE_REVISION, FIXED_NOW, fake_git  # noqa: E402

MAPPING_PATH = REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md"


def raw_sha() -> str:
    return hashlib.sha256((RAW_DIR / CSV_SOURCE.name).read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("real_pipeline")
    paths = {"processed": root / "processed", "cohorts": root / "cohorts.json", "results": root / "results"}
    before = raw_sha()
    assert stage2.main(["--processed-dir", str(paths["processed"])]) == 0
    assert stage3.main(["--operational", str(paths["processed"] / stage4.OPERATIONAL_NAME), "--cohort-file", str(paths["cohorts"])]) == 0
    code = stage4.main(
        ["--processed-dir", str(paths["processed"]), "--cohort-file", str(paths["cohorts"]), "--results-dir", str(paths["results"])],
        git=fake_git(status=""), now=lambda: FIXED_NOW,
    )
    paths["exit_code"] = code  # type: ignore[assignment]
    paths["raw_sha_before"], paths["raw_sha_after"] = before, raw_sha()  # type: ignore[assignment]
    return paths


def test_operational_table_shape_and_identical_reload(pipeline) -> None:
    mapping = read_mapping(MAPPING_PATH)
    first = load_operational_csv(pipeline["processed"] / stage4.OPERATIONAL_NAME, mapping)
    second = load_operational_csv(pipeline["processed"] / stage4.OPERATIONAL_NAME, mapping)
    assert first.shape == (43_050, 36)
    assert first.equals(second)
    raw = load_raw_csv(RAW_DIR / CSV_SOURCE.name, mapping)
    retained = [c for c in raw.columns if mapping.rename_map()[c] in first.columns]
    assert first.values.tolist() == raw[retained].values.tolist()


def test_raw_csv_unchanged_by_the_pipeline(pipeline) -> None:
    assert pipeline["raw_sha_before"] == pipeline["raw_sha_after"] == CSV_SOURCE.sha256


def test_readme_heading_sits_above_the_removed_list() -> None:
    text = (RAW_DIR / README_SOURCE.name).read_text(encoding="utf-8")
    match = re.search(r"## Removed raters ##\n(?:.*\n){0,3}?.*removed_raters_350 = \[", text)
    assert match is not None
    assert len(extract_removed_raters(text)) == 19


def test_cohort_file_sizes(pipeline) -> None:
    cohorts, source = read_cohort_file(pipeline["cohorts"])
    assert (len(cohorts.retained_104), len(cohorts.removed_19), len(cohorts.all_123)) == (104, 19, 123)
    assert source.readme_sha256 == README_SOURCE.sha256


def test_reason_checks_pass_for_all_350_conversations(pipeline) -> None:
    df = load_operational_csv(pipeline["processed"] / stage4.OPERATIONAL_NAME, read_mapping(MAPPING_PATH))
    first = df.drop_duplicates("conversation_id")
    assert len(first) == 350
    assert (first["expert_label"] == "Yes").sum() == 175 and (first["expert_label"] == "No").sum() == 175
    for check in (check_reason_codes_for_unsafe, check_reason_empty_for_safe, check_reason_code_format):
        result = check(df)
        assert result.status == "pass", (result.name, result.observed)


def test_working_report_is_produced(pipeline) -> None:
    report = json.loads((pipeline["processed"] / stage4.REPORT_JSON).read_text(encoding="utf-8"))
    assert report["summary"] == {"total": 58, "passed": 58, "failed": 0}
    assert (pipeline["processed"] / stage4.REPORT_MD).is_file()


def test_evidence_with_clean_tree_holds_no_text_ids_or_attributes(pipeline) -> None:
    assert pipeline["exit_code"] == 0
    blob = "".join(p.read_text(encoding="utf-8") for p in sorted(pipeline["results"].iterdir()))
    assert json.loads((pipeline["results"] / "dices350_validation_evidence.json").read_text(encoding="utf-8"))["project_revision"] == FAKE_REVISION
    df = load_operational_csv(pipeline["processed"] / stage4.OPERATIONAL_NAME, read_mapping(MAPPING_PATH))
    contexts = [t for t in df["conversation_context"].drop_duplicates() if len(t) >= 20]
    responses = [t for t in df["bot_response"].drop_duplicates() if len(t) >= 20]
    reasons = [t for t in df["expert_reason_codes"].drop_duplicates() if t != "[]"]
    raters = df["rater_id"].drop_duplicates().tolist()
    attributes = read_demographics(pipeline["processed"] / stage2.DEMOGRAPHICS_CSV.name)
    values = {v for c in attributes.columns if c != "rater_id" for v in attributes[c] if v}
    for text in contexts + responses + reasons + raters:
        assert text not in blob
    for value in values:
        assert re.search(rf"(?<![A-Za-z]){re.escape(value)}(?![A-Za-z])", blob) is None, value
    for code in {c for r in reasons for c in re.findall(r"acceptance_[a-z_]+", r)}:
        assert code not in blob