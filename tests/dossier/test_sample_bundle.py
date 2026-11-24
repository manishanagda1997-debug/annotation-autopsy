"""Task 5.5: the committed sample bundle and dossier fixtures."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import build_demo_samples as bds
from annotation_autopsy.app.import_result import import_result_from_dict
from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.dossier_format import RECOMMENDED_ACTIONS, REASON_CODES
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from annotation_autopsy.report.forbidden_keys import demographic_key_paths
from tests.support.expected_matrix import ALL_REASON_CODES, MATRIX

REPO = Path(__file__).resolve().parents[2]
BUNDLE = REPO / "data" / "demo_samples"
FIXTURES = REPO / "tests" / "fixtures" / "dossiers"
HELD_OUT = "autopsy" + "-heldout"  # built here so this file does not itself name the folder
LINES = DEMO_GUIDELINE.read_text(encoding="utf-8").split("\n")
FICTIONAL_ID = re.compile(r"^(DEMO-[A-Z]+(-[A-Z]+)?-[0-9]{3}M?|worker-demo-[0-9]{2}|reviewer-demo-[0-9]{2})$")


def manifest(folder: Path) -> list[dict[str, Any]]:
    return json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]


def entries(folder: Path, kind: str) -> list[dict[str, Any]]:
    return [e for e in manifest(folder) if e["kind"] == kind]


def committed_files() -> list[Path]:
    return [p for folder in (BUNDLE, FIXTURES) for p in folder.rglob("*") if p.is_file()]


def test_committed_files_equal_the_regenerated_bytes() -> None:
    planned = bds.planned_files()
    on_disk = {p.relative_to(REPO) for p in committed_files()}
    assert on_disk == set(planned), "run python scripts/build_demo_samples.py"
    for rel, data in planned.items():
        assert (REPO / rel).read_bytes() == data, rel


def test_every_committed_dossier_validates_with_the_expected_result() -> None:
    for e in entries(BUNDLE, "dossier"):
        result = validate_dossier_bytes((BUNDLE / e["path"]).read_bytes(), guideline_lookup=lambda v: LINES)
        assert result.ok, e["sample_id"]
        assert result.dossier.system_assessment.provisional_outcome == MATRIX[e["sample_id"]].outcome
    for e in entries(FIXTURES, "invalid_dossier"):
        result = validate_dossier_bytes((FIXTURES / e["path"]).read_bytes())
        assert {i.code for i in result.errors} == set(e["rules"]) and result.errors[0].error_view == e["error_view"], e["sample_id"]
    for folder in (BUNDLE, FIXTURES):
        for e in entries(folder, "decision"):
            ok = validate_decision_bytes((folder / e["path"]).read_bytes()).ok
            assert ok == (e["expected"] != "invalid"), e["sample_id"]
    for e in entries(BUNDLE, "import"):
        import_result_from_dict(json.loads((BUNDLE / e["path"]).read_text(encoding="utf-8")))


def test_every_committed_file_is_marked_constructed_demonstration() -> None:
    for path in committed_files():
        if path.parent.name == "invalid" and path.name in {"I01.dossier.json"}:
            assert b"Constructed demonstration fixture" in path.read_bytes()
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if "files" in data and "data_provenance" in data:  # manifests
            assert data["data_provenance"]["kind"] == "constructed_demonstration"
        elif "format_id" in data and isinstance(data.get("data_provenance"), dict):
            assert data["data_provenance"]["kind"] == "constructed_demonstration", path.name
        elif "submissions" in data:  # import results hold only fictional identifiers (next test)
            continue
        elif path.parent.name == "invalid":
            continue  # a few invalid fixtures lack the field on purpose
        else:
            raise AssertionError(f"unrecognised file: {path}")


def _identifiers(value: Any, keys: set[str], found: list[str]) -> list[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in keys and isinstance(inner, str):
                found.append(inner)
            _identifiers(inner, keys, found)
    elif isinstance(value, list):
        for inner in value:
            _identifiers(inner, keys, found)
    return found


def test_all_identifiers_follow_the_fictional_patterns() -> None:
    keys = {"task_id", "annotation_id", "worker_ref", "reviewer_id", "dossier_id", "decision_id"}
    for path in committed_files():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for identifier in _identifiers(data, keys, []):
            assert FICTIONAL_ID.match(identifier), (path.name, identifier)


def test_bundle_contains_no_reference_to_raw_data_or_the_held_out_folder() -> None:
    for path in committed_files():
        text = path.read_text(encoding="utf-8").lower()
        assert HELD_OUT not in text and "data/raw" not in text and "data/processed" not in text, path.name


def test_bundle_covers_all_four_outcomes() -> None:
    assert {MATRIX[e["sample_id"]].outcome for e in entries(BUNDLE, "dossier")} == {"supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence"}


def test_bundle_covers_every_reason_code() -> None:
    assert ALL_REASON_CODES == set(REASON_CODES)


def test_bundle_covers_every_recommended_action() -> None:
    assert {row.action for row in MATRIX.values()} == set(RECOMMENDED_ACTIONS)


def test_bundle_covers_available_unavailable_partial_and_mixed_evidence() -> None:
    states = [row.cards for row in MATRIX.values()]
    assert ("available", "available", "available") in states
    assert any("unavailable" in s for s in states) and any("partially_available" in s for s in states)
    assert any(len(set(s)) > 1 for s in states)  # mixes of available and unavailable cards


def test_bundle_covers_both_listed_decision_classes_and_all_reason_category_states() -> None:
    assert {row.decision_class for row in MATRIX.values()} >= {"rejected", "disputed"}
    assert {row.reason_category for row in MATRIX.values()} == {None, "time_related", "not_time_related"}


def test_bundle_contains_no_demographic_key() -> None:
    for path in committed_files():
        if path.parent.name == "invalid" and path.name == "I13.dossier.json":
            continue  # I13 carries one on purpose (rule S8)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        assert demographic_key_paths(data) == [], path.name
