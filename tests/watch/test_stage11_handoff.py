"""Stage 6 task 11: the Stage 11 handoff contract."""

from __future__ import annotations

from pathlib import Path

from annotation_autopsy.watch import formats
from annotation_autopsy.watch.review import FOLDERS, load_rule_records
from tests.watch.test_review import load_records_from
from tests.fixtures.watch_review import PROJECT, change, proposal, reversal

ROOT = Path(__file__).resolve().parents[2]
STAGE11_DESIGN = ROOT / ".kiro" / "specs" / "app-results" / "design.md"


def test_stage11_contract_matches_watch_schema() -> None:
    schemas = formats.json_schemas()
    design = " ".join(STAGE11_DESIGN.read_text(encoding="utf-8").split())
    for name in ("rule_proposals/", "rule_changes/", "rule_declines/", "rule_reversals/", "load_rule_records"):
        assert name in design
    assert set(FOLDERS) == {"rule_proposals", "rule_changes", "rule_declines", "rule_reversals"}
    for fmt in ("report", "flag", "coverage", "constructed-observations", "flag-outcome", "evidence-feedback",
                "rule-proposal", "rule-change", "rule-decline", "rule-reversal", "access-log", "manifest"):
        assert f"annotation-autopsy-watch-{fmt}" in schemas
    assert callable(load_rule_records)


def test_dossier_format_remains_1_0() -> None:
    from annotation_autopsy.report import dossier_format
    text = Path(dossier_format.__file__).read_text(encoding="utf-8")
    assert '"1.0"' in text
    watch_sources = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "annotation_autopsy" / "watch").glob("*.py"))
    assert "dossier_format" not in watch_sources and "evidence_cards" not in watch_sources


def test_rule_review_page_belongs_to_stage11_and_counts_rule_usage() -> None:
    stage6 = (ROOT / ".kiro" / "specs" / "annotator-watch-report" / "design.md").read_text(encoding="utf-8")
    assert "The rule-review page belongs to Stage 11." in stage6
    records = load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1)]})
    assert records.groups[("T1", PROJECT, "safety_rating")]["change:add_exception"] == 1


def test_rule_review_page_uses_signal_project_task_groups() -> None:
    records = load_records_from({"rule_proposals": [proposal(1), proposal(2, signal="T2")],
                                 "rule_changes": [change(1, 1)], "rule_reversals": [reversal(1, 1)]})
    assert set(records.groups) == {("T1", PROJECT, "safety_rating"), ("T2", PROJECT, "safety_rating")}
    assert all(len(key) == 3 for key in records.groups)
