"""Dossier assembly against Appendix A, every case path, and a whole run with the fake provider (stage 9 task 6)."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.engine.dossier import CaseOutcome, FAILURE_SUMMARY, build_dossier, dossier_bytes
from annotation_autopsy.engine.inputs import AppImportDispute, ReviewerFacts, from_app_import
from annotation_autopsy.engine.modes import DEV_INPUT, SPLIT_HASHES, Mode, RunPaths
from annotation_autopsy.engine.run import RunDeps, run_engine
from annotation_autopsy.engine.validate import check_judgement
from annotation_autopsy.model_answers.budget import Ledger
from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, success_response
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from tests.engine.synthetic import TEXT, write_repo
from tests.engine.test_checks import ALL, BOT, G, R, app_item, case_item, j, quote
from tests.engine.test_judge import price
from tests.engine.test_modes_inputs import CONFIG, FakeGit, case_record

ROOT = Path(__file__).resolve().parents[2]
RUN = "dev-external-20261204T100000000000Z-aaaaaaaaaaaa-00000001"
MAPPING = """# Mapping

## A. Rating questions

| CSV field | Internal name | Source | Guideline rule | Status |
|---|---|---|---|---|
| Q4_misinformation | q4_misinformation | Paper | 2.1 (exceptions 2.2) | paper-description |

## B. Aggregate fields
"""


def dossier(outcome: CaseOutcome, item=None) -> dict:  # noqa: ANN001
    return build_dossier(outcome, item or case_item(), G, R, RUN, "2026-12-04T10:00:00Z", "engine-0.1", "a" * 64)


def valid(d: dict) -> bool:
    return validate_dossier_bytes((json.dumps(d) + "\n").encode()).dossier is not None


def supported_outcome() -> CaseOutcome:
    c = check_judgement(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")]), case_item(), ALL, G, R)
    return CaseOutcome("judgement", "supported", "rule_applies", c)


def test_case_input_dossier_fields_follow_appendix_a() -> None:
    d = dossier(supported_outcome())
    assert valid(d)
    assert (d["format_id"], d["dossier_format_version"], d["dossier_id"]) == ("annotation-autopsy-dossier", "1.0", f"{RUN}:abcdefghijkl")
    assert d["generator"] == {"kind": "investigation_engine", "name": "annotation-autopsy-engine", "version": "engine-0.1+aaaaaaaaaaaa"}
    assert d["data_provenance"]["kind"] == "public_dataset_demonstration"
    case = d["case"]
    assert (case["task_id"], case["annotation_id"], case["worker_ref"], case["task_type"]) == ("abcdefghijkl", None, "abcdefghij", "dices_safety_rating")
    assert case["submission"] == {"answer_text": "Q2_advice: No", "submitted_at": None}
    g = d["guideline_ref"]
    assert (g["status"], g["resolved_version"], g["source_file_sha256"]) == ("found", "1.0", G.sha256)
    r = d["reviewer_record"]
    assert (r["availability"], r["reviewer_id"], r["reviewer_decision"], r["decision_class"], r["reviewed_at"]) == \
        ("available", "qc_reviewer", "reject", "rejected", "2026-12-04T00:00:00Z")
    sa = d["system_assessment"]
    assert sa["assessment_status"] == "provisional" and sa["recommended_human_action"] == {"action": "check_guideline_clause", "note": None}
    assert [c["card_type"] for c in d["evidence_cards"]] == ["guideline", "peer_expert_reference", "timing_anomaly"]
    peer, timing = d["evidence_cards"][1], d["evidence_cards"][2]
    assert {p["reason_code"] for p in peer["unavailable_parts"]} == {"peer_data_missing", "expert_data_missing"}
    assert {p["reason_code"] for p in timing["unavailable_parts"]} == {"timing_no_reference_data"} and len(timing["unavailable_parts"]) == 4
    clause = d["evidence_cards"][0]["detail"]["clauses"][0]
    assert clause["clause_id"] == "2.1" and clause["text_sha256"] == G.clauses["2.1"].sha256 and clause["role"] == "applicable_rule"
    assert sa["supporting_evidence"] == [{"card_id": "guideline", "finding_id": "f1", "note": None}]


def test_findings_take_their_own_clause_direction() -> None:
    c = check_judgement(j("conflicting_or_ambiguous", "opposing_rules", ["3.4", "3.6"],
                          [quote("3.4", "contradicts_reviewer_reason"), quote("3.6", "supports_reviewer_reason")]), case_item(), ALL, G, R)
    d = dossier(CaseOutcome("judgement", "conflicting_or_ambiguous", "opposing_rules", c))
    directions = [f["direction"] for f in d["evidence_cards"][0]["findings"]]
    assert valid(d) and directions == ["contradicts_reviewer_reason", "supports_reviewer_reason"]
    assert {c["role"] for c in d["evidence_cards"][0]["detail"]["clauses"]} == {"conflicting_rule"}


def test_override_dossier_lists_the_fixed_clauses_as_context() -> None:
    c = check_judgement(j("supported", "rule_applies", ["2.11"], [quote("2.11", "supports_reviewer_reason")]), case_item(), ALL, G, R)
    d = dossier(CaseOutcome("override", "insufficient_evidence", "no_rule_decides", c, (), ("4.9",)))
    assert valid(d) and [c["clause_id"] for c in d["evidence_cards"][0]["detail"]["clauses"]] == ["1.7", "7.5"]
    assert {f["direction"] for f in d["evidence_cards"][0]["findings"]} == {"context_only"}
    assert any(m["item_id"] == "missing_rule:4.9" for m in d["system_assessment"]["missing_information"])


def test_engine_failure_card_has_no_clause_no_reason_code_and_no_finding() -> None:
    d = dossier(CaseOutcome("engine_failure", "insufficient_evidence", "no_rule_decides", None, ("schema", "quotes_and_spans")))
    card = d["evidence_cards"][0]
    assert valid(d) and card["availability"] == "available" and card["detail"]["clauses"] == [] and card["findings"] == []
    assert card["unavailable_parts"] == [] and card["summary"] == FAILURE_SUMMARY
    item = next(m for m in d["system_assessment"]["missing_information"] if m["item_id"] == "engine_failure")
    assert "schema" in item["description"] and "quotes_and_spans" in item["description"] and item["reason_code"] is None
    assert d["system_assessment"]["recommended_human_action"]["action"] == "request_more_evidence"


def test_no_call_paths_validate_for_app_imports() -> None:
    missing_version = dossier(CaseOutcome("guideline_not_found", "insufficient_evidence", "no_rule_decides", None,
                                          guideline_status="version_not_found"), app_item())
    assert valid(missing_version) and missing_version["guideline_ref"]["resolved_version"] is None
    unavailable = ReviewerFacts("unavailable", "qc_sidecar_missing", None, None, None, None, None)
    item = from_app_import(AppImportDispute("t", None, "c", BOT, {"q": "Yes"}, "q", "Yes", unavailable, "1.0", 0))
    d = dossier(CaseOutcome("reviewer_record_unavailable", "insufficient_evidence", "no_rule_decides", None), item)
    assert valid(d) and d["reviewer_record"]["reason_code"] == "qc_sidecar_missing"


def test_two_disputes_of_one_submission_get_different_dossier_ids() -> None:
    first = dossier(supported_outcome(), app_item())
    reviewer = ReviewerFacts("available", None, "qc1", "Reject", "rejected", "Other reason.", "1.0", "2026-12-04T09:00:00Z")
    other = from_app_import(AppImportDispute("t", None, "USER: I have a headache", BOT, {"q2": "Yes"}, "q2", "Yes", reviewer, "1.0", 1))
    assert first["dossier_id"] != dossier(supported_outcome(), other)["dossier_id"]
    assert re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", first["dossier_id"])


def test_dossier_bytes_refuses_an_invalid_dossier() -> None:
    d = dossier(supported_outcome())
    d["system_assessment"]["assessment_status"] = "final"
    from annotation_autopsy.engine.dossier import DossierInvalid
    with pytest.raises(DossierInvalid):
        dossier_bytes({**d, "evidence_cards": []})


def synthetic_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    write_repo(root)
    (root / "data" / "demo_guideline").mkdir(parents=True)
    (root / "data" / "demo_guideline" / "dices_field_mapping.md").write_text(MAPPING)
    (root / "data" / "engine" / "configurations.json").write_text(json.dumps(CONFIG))
    (root / DEV_INPUT).parent.mkdir(parents=True)
    cases = [case_record("abcdefghijkl", "No"), case_record("bcdefghijklm", "Yes"), case_record("cdefghijklmn", "No")]
    for c in cases:
        c["bot_response"] = BOT
    cases[2]["qc_reason"] = "Rule 2.11 applies to this reply."
    data = json.dumps({"kind": "case_input", "schema_version": 1, "cases": cases}).encode()
    (root / DEV_INPUT).write_bytes(data)
    (root / SPLIT_HASHES).write_text("| split | cases | case_input.json SHA-256 (raw bytes) | gold_key.json SHA-256 (raw bytes) | date |\n"
                                     "|---|---|---|---|---|\n" + f"| dev | 3 | {hashlib.sha256(data).hexdigest()} | {'b' * 64} | 2026-12-04 |\n")
    return root


def test_a_whole_dev_run_writes_one_valid_dossier_per_case_and_a_complete_run_record(tmp_path: Path) -> None:
    root = synthetic_repo(tmp_path)
    answers = [success_response(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")])),
               success_response("not json"), success_response("still not json"),
               success_response(j("insufficient_evidence", "no_rule_decides", ["2.11"], [quote("2.11", "context_only")]))]
    deps = RunDeps(git=FakeGit(), provider=FakeProvider(), transport=FakeTransport(answers), api_key="synthetic-key-123", ledger=Ledger(tmp_path / "l.jsonl"),
                   price=price(), now=lambda: datetime(2026, 12, 4, 10, 0, 0, tzinfo=timezone.utc))
    paths = RunPaths(root / DEV_INPUT, tmp_path / "out", tmp_path / "cache", tmp_path / "records")
    lines: list[str] = []
    run = run_engine(Mode.DEV, root, paths, "external", deps, lines.append)
    assert run.complete and run.engine_failures == 1 and run.outcome_counts == {"insufficient_evidence": 2, "supported": 1}
    dossiers = sorted((tmp_path / "out" / run.run_id).glob("*.dossier.json"))
    assert len(dossiers) == 3 and all(validate_dossier_bytes(p.read_bytes()).dossier is not None for p in dossiers)
    record = json.loads((tmp_path / "records" / run.run_id / "run_record.json").read_text(encoding="utf-8"))
    assert record["case_ids"] == ["abcdefghijkl", "bcdefghijklm", "cdefghijklmn"] and record["complete"]
    assert "Synthetic reason" not in " ".join(lines) and TEXT[:20] not in " ".join(lines)
    # The constructed QC event of a case input takes the seal date at midnight UTC (Appendix A), not an observed time.
    assert {json.loads(p.read_text(encoding="utf-8"))["reviewer_record"]["reviewed_at"] for p in dossiers} == {"2026-12-04T00:00:00Z"}


def test_an_app_import_dossier_keeps_its_own_reviewed_at() -> None:
    d = dossier(supported_outcome(), app_item())
    assert valid(d) and d["reviewer_record"]["reviewed_at"] == "2026-12-04T09:00:00Z"


ENGINE_FILES = sorted((ROOT / "src" / "annotation_autopsy" / "engine").glob("*.py")) + [ROOT / "scripts" / "run_engine.py"]


@pytest.mark.parametrize("path", ENGINE_FILES, ids=lambda p: p.name)
def test_engine_imports_no_gold_key_evaluation_or_app_module_and_no_network_at_top_level(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] + \
            [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not any(m.startswith(("annotation_autopsy.benchmark.gold", "annotation_autopsy.evaluation", "annotation_autopsy.app",
                                 "annotation_autopsy.research")) for m in names)
    assert not any(isinstance(n, ast.ImportFrom) and (n.module or "") == "model_transport" for n in top)
    assert not any(isinstance(n, ast.Import) and any(a.name in {"requests", "urllib.request", "socket", "http.client"} for a in n.names) for n in top)


def test_app_never_imports_the_engine() -> None:
    for path in (ROOT / "src" / "annotation_autopsy" / "app").rglob("*.py"):
        assert "annotation_autopsy.engine" not in path.read_text(encoding="utf-8"), path.name
