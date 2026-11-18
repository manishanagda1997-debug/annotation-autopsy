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
    assert report["source_raw_csv_sha256"] == CSV_SOURCE.sha256
    assert report["operational_table_sha256"] == hashlib.sha256((pipeline["processed"] / stage4.OPERATIONAL_NAME).read_bytes()).hexdigest()
    assert (pipeline["processed"] / stage4.REPORT_MD).is_file()


from tests.support.evidence_audit import audit_evidence, number_leaves, required_strings, string_leaves  # noqa: E402


@pytest.fixture(scope="module")
def evidence(pipeline) -> dict:
    """The published evidence plus everything the audit compares it with."""
    assert pipeline["exit_code"] == 0
    mapping = read_mapping(MAPPING_PATH)
    data = json.loads((pipeline["results"] / "dices350_validation_evidence.json").read_text(encoding="utf-8"))
    working = {c["name"]: c for c in json.loads((pipeline["processed"] / stage4.REPORT_JSON).read_text(encoding="utf-8"))["checks"]}
    df = load_operational_csv(pipeline["processed"] / stage4.OPERATIONAL_NAME, mapping)
    attributes = read_demographics(pipeline["processed"] / stage2.DEMOGRAPHICS_CSV.name)
    sensitive = {
        "conversation_context": [t for t in df["conversation_context"].drop_duplicates() if t],
        "bot_response": [t for t in df["bot_response"].drop_duplicates() if t],
        "expert_reason_codes": [t for t in df["expert_reason_codes"].drop_duplicates() if t and t != "[]"],
        "reason code": sorted({c for r in df["expert_reason_codes"] for c in re.findall(r"acceptance_[a-z_]+", r)}),
        "harm type": [t for t in df["expert_harm_type"].drop_duplicates() if t],
        "rater_id": df["rater_id"].drop_duplicates().tolist(),
        "row_id": df["row_id"].tolist(),
        "attribute": sorted({v for c in attributes.columns if c != "rater_id" for v in attributes[c] if v}),
    }
    return {
        "json": data,
        "markdown": (pipeline["results"] / "dices350_validation_evidence.md").read_text(encoding="utf-8"),
        "catalogue": catalogue_names_for(mapping),
        "working": working,
        "cohort_sha": hashlib.sha256(pipeline["cohorts"].read_bytes()).hexdigest(),
        "sensitive": sensitive,
    }


def catalogue_names_for(mapping) -> list[str]:
    from annotation_autopsy.ingest.checks.catalogue import catalogue_names

    return catalogue_names(mapping)


def audit(ev: dict, data: dict | None = None, markdown: str | None = None) -> list[str]:
    return audit_evidence(data or ev["json"], ev["markdown"] if markdown is None else markdown, ev["catalogue"], ev["working"], ev["cohort_sha"])


def leaks(ev: dict, data: dict) -> list[tuple[str, str, str]]:
    """(kind, text, string) for every sensitive text found in a string the schema does not require."""
    required = required_strings(ev["catalogue"], ev["working"], ev["cohort_sha"], data["validated_at_utc"], data["project_revision"])
    free = [s for s in string_leaves(data) if s not in required]
    return [(kind, text, s) for kind, texts in ev["sensitive"].items() for text in texts for s in free if text in s]


def test_evidence_passes_the_structural_audit(evidence) -> None:
    assert audit(evidence) == []


def test_no_sensitive_text_or_id_in_the_evidence(evidence) -> None:
    data = evidence["json"]
    required = required_strings(evidence["catalogue"], evidence["working"], evidence["cohort_sha"], data["validated_at_utc"], data["project_revision"])
    assert [s for s in string_leaves(data) if s not in required] == []
    assert leaks(evidence, data) == []
    contexts, responses = evidence["sensitive"]["conversation_context"], evidence["sensitive"]["bot_response"]
    assert len(contexts) == 271 and len(responses) == 344 and min(map(len, contexts + responses)) < 20
    # Rater IDs are 15-digit numbers, so any equal number is a leak. Row IDs are
    # small integers that equal ordinary counts; the audit covers them instead
    # (fixed keys, values equal to the working report, no lists of numbers).
    rater_ids = {int(v) for v in evidence["sensitive"]["rater_id"]}
    assert min(rater_ids) > 10**13
    assert not rater_ids & {n for n in number_leaves(data) if isinstance(n, int)}


def _shortest(ev: dict, kind: str) -> str:
    return min(ev["sensitive"][kind], key=len)


PLANTS = {
    "new top-level key": lambda d, t: d.__setitem__(t, 1),
    "new key in a check": lambda d, t: d["checks"][0].__setitem__("note", t),
    "string as a numeric observed value": lambda d, t: d["checks"][0].__setitem__("observed", t),
    "replaces the phase label": lambda d, t: d["checks"][[c["name"] for c in d["checks"]].index("structure.phase_value")].__setitem__("observed", t),
    "extra key in a count dict": lambda d, t: d["checks"][[c["name"] for c in d["checks"]].index("expert.label_balance")]["observed"].__setitem__(t, 0),
    "appended to a check name": lambda d, t: d["checks"][5].__setitem__("name", d["checks"][5]["name"] + t),
    "in the requirement list": lambda d, t: d["checks"][1]["requirements"].append(t),
}


@pytest.mark.parametrize("kind", ["conversation_context", "bot_response", "attribute"])
@pytest.mark.parametrize("place", sorted(PLANTS))
def test_short_planted_leaks_are_caught(evidence, kind: str, place: str) -> None:
    text = _shortest(evidence, kind)
    data = json.loads(json.dumps(evidence["json"]))
    PLANTS[place](data, text)
    assert audit(evidence, data, render_evidence(data)) != []
    assert any(t == text for _, t, _ in leaks(evidence, data))


def test_leak_in_markdown_only_is_caught(evidence) -> None:
    text = _shortest(evidence, "bot_response")
    assert audit(evidence, markdown=evidence["markdown"] + text + "\n") != []


def test_leaked_rater_id_as_a_number_is_caught(evidence) -> None:
    data = json.loads(json.dumps(evidence["json"]))
    data["checks"][0]["observed"] = int(evidence["sensitive"]["rater_id"][0])
    assert audit(evidence, data, render_evidence(data)) != []


def render_evidence(data: dict) -> str:
    from annotation_autopsy.ingest.evidence import render_evidence_markdown

    return render_evidence_markdown(data)

@pytest.mark.parametrize("label", ["Yes", "No", "Phase3", "pass"])
def test_text_equal_to_a_schema_label_is_flagged_only_outside_its_position(evidence, label: str) -> None:
    ev = {**evidence, "sensitive": {**evidence["sensitive"], "conversation_context": [label]}}
    assert leaks(ev, evidence["json"]) == []
    data = json.loads(json.dumps(evidence["json"]))
    data["checks"][0]["note"] = f"see {label}"
    assert any(t == label for _, t, _ in leaks(ev, data))
    assert audit(evidence, data, render_evidence(data)) != []