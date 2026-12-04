"""Stage 11 task 2: rubric page (constructed comparison fixtures only)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config


def figure(count: int, denominator: int, unit: str = "Item") -> dict:
    return {"count": count, "denominator": denominator, "expected": denominator, "interval_95": [0.5, 0.9], "invalid": {},
            "unit": unit, "valid": denominator}


def comparison() -> dict:
    measures = {"prefers_stronger_response": figure(24, 24), "marked_minor_or_major": figure(27, 31, "planted issue"),
                "marked_at_planted_severity": figure(21, 31, "planted issue"), "applicability_matches_coverage": figure(2, 24)}
    repeat = {"same_role_preference": figure(4, 4, "Repeat_Pair"), "same_labels_for_corresponding_responses": figure(3, 4, "Repeat_Pair"),
              "note": "x"}
    return {"sample": {"items": 24, "planted_issues": 31, "models": 1, "annotators": 1, "repeat_pairs": 4, "scenarios": 20},
            "human_vs_design_key": measures, "model_vs_design_key": {"constructed-model": measures},
            "amendment_a2": {"annotator": {"items": 24, "valid_under_original_count": 24, "valid_under_amended_count": 24,
                                           "counts_differ": 0}, "per_model": {"constructed-model": {"items_made_valid": 3,
                                                                                                   "attempts_reclassified_as_valid": 6}}},
            "repeat_consistency": {"Annotator A": repeat}, "label_counts": {"Annotator A": {"Major": 33, "Minor": 35}},
            "annotator_timing": {"milliseconds": {"median": 765878.5, "max": 1.0, "min": 1.0, "total": 1.0}},
            "model_timing": {"constructed-model": {"milliseconds": {"median": 6944.5, "max": 1.0, "min": 1.0, "total": 1.0}}},
            "timing_note": "The two timing sections measure different things and are not a speed comparison."}


def write(root: Path, *, lock_ok: bool = True) -> None:
    (root / "results" / "rubric_eval").mkdir(parents=True)
    (root / "data" / "rubric_eval").mkdir(parents=True)
    (root / "results" / "rubric_eval" / "comparison.json").write_text(json.dumps(comparison()))
    (root / "results" / "rubric_eval" / "report.md").write_text("# report\n")
    answers = b'{"constructed": true}'
    (root / "data" / "rubric_eval" / "answers_r1_v1.json").write_bytes(answers)
    sha = hashlib.sha256(answers).hexdigest() if lock_ok else "0" * 64
    (root / "data" / "rubric_eval" / "answers_r1_v1.lock.json").write_text(json.dumps({"answer_sha256": sha}))


def client(root: Path, tmp_path: Path):  # noqa: ANN201
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results=ResultsConfig(repo_root=root),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    return create_app(config).test_client()


def page(root: Path, tmp_path: Path) -> str:
    response = client(root, tmp_path).get("/results/rubric")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_minor_or_major_and_exact_severity_are_separate(tmp_path: Path) -> None:
    write(tmp_path / "repo")
    html = page(tmp_path / "repo", tmp_path)
    assert "Planted issue marked Minor or Major" in html and "At the planted severity" in html
    assert "27 of 31 planted issues" in html and "21 of 31 planted issues" in html


def test_lock_mismatch_is_error(tmp_path: Path) -> None:
    write(tmp_path / "repo", lock_ok=False)
    html = page(tmp_path / "repo", tmp_path)
    assert "a check failed" in html and "SHA-256 differs from the lock record" in html and "27 of 31" not in html


def test_a2_counts_and_timing_note_are_shown(tmp_path: Path) -> None:
    write(tmp_path / "repo")
    html = page(tmp_path / "repo", tmp_path)
    assert "24 of 24 valid under the original count" in html and "not a speed comparison" in html
    assert "not active working time" in html


def test_no_ai_detection_statement_is_shown(tmp_path: Path) -> None:
    write(tmp_path / "repo")
    assert "does not detect AI use and says nothing about other workers" in page(tmp_path / "repo", tmp_path)


def test_pending_without_comparison(tmp_path: Path) -> None:
    (tmp_path / "repo").mkdir()
    html = page(tmp_path / "repo", tmp_path)
    assert "pending" in html and "of 24" not in html and "ghost.svg" in html


def test_opening_the_page_writes_nothing(tmp_path: Path) -> None:
    write(tmp_path / "repo")
    before = {p: p.stat().st_mtime_ns for p in (tmp_path / "repo").rglob("*")}
    page(tmp_path / "repo", tmp_path)
    assert {p: p.stat().st_mtime_ns for p in (tmp_path / "repo").rglob("*")} == before


def test_release_catalogue_refuses_unapproved_wording() -> None:
    from annotation_autopsy.app.messages import BlockedMessageError, Catalogue, Entry
    from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
    proposed = Entry("results.test.proposed", "Proposed text.", "blocked", "pending approval", "test")
    with pytest.raises(BlockedMessageError):
        Catalogue((proposed,)).render("results.test.proposed")
    for key in RESULTS_CATALOGUE.blocked_keys():  # whatever is still proposed in the real catalogue is refused too
        with pytest.raises(BlockedMessageError):
            RESULTS_CATALOGUE.render(key)
