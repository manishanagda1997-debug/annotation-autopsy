"""Constructed invalid dossier fixtures I01 to I25, decision file samples D01 to D15 and sample import results.

Fictional data only (design section 8). Each invalid fixture has exactly one defect and names the rule
and error view it must produce. This module imports no UI library.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from annotation_autopsy.report.constructed_samples import PROVENANCE_STATEMENT, serialise, sha256_hex
from annotation_autopsy.report.sample_dossiers import sample

Obj = dict[str, Any]


# ---------------------------------------------------------------- invalid dossier fixtures


@dataclass(frozen=True)
class InvalidFixture:
    fixture_id: str
    defect: str
    rules: tuple[str, ...]
    error_view: str
    build: Callable[[], bytes]
    committed: bool = True


def _s(sample_id: str) -> Obj:
    return sample(sample_id)


def _bytes(obj: Obj) -> bytes:
    return serialise(obj)


def _i02() -> bytes:
    return b'{"format_id": "annotation-autopsy-dossier", "padding": "' + b"x" * (2 * 1024 * 1024) + b'"}\n'


def _i06() -> bytes:
    obj = _s("S01")
    del obj["system_assessment"]["provisional_outcome"]
    return _bytes(obj)


def _set(sample_id: str, path: list[str | int], value: Any) -> bytes:
    obj = _s(sample_id)
    parent: Any = obj
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    return _bytes(obj)


def _i09() -> bytes:
    obj = _s("S07")  # guideline unavailable
    obj["system_assessment"]["provisional_outcome"] = "supported"
    obj["system_assessment"]["missing_information"] = []
    return _bytes(obj)


def _i10() -> bytes:
    obj = _s("S01")
    obj["evidence_cards"][1]["findings"][0]["direction"] = "supports_reviewer_reason"
    a = obj["system_assessment"]
    ref = next(r for r in a["context_evidence"] if r["card_id"] == "CARD-PEER-EXPERT")
    a["context_evidence"].remove(ref)
    a["supporting_evidence"].append(ref)
    return _bytes(obj)


def _i11() -> bytes:
    obj = _s("S01")
    clause = obj["evidence_cards"][0]["detail"]["clauses"][0]
    clause["text"] = clause["text"] + " (changed after hashing)"
    return _bytes(obj)


def _i12() -> bytes:
    obj = _s("S01")
    obj["guideline_ref"].update(status="version_not_found", resolved_version=None)
    return _bytes(obj)


def _i13() -> bytes:
    obj = _s("S01")
    obj["evidence_cards"][0]["rater_gender"] = "fictional value"
    return _bytes(obj)


def _i15() -> bytes:
    obj = _s("S01")
    second = copy.deepcopy(obj["evidence_cards"][2])
    second["card_id"] = "CARD-TIMING-2"
    obj["evidence_cards"][1] = second
    a = obj["system_assessment"]
    a["context_evidence"] = [r for r in a["context_evidence"] if r["card_id"] != "CARD-PEER-EXPERT"]
    return _bytes(obj)


def _i16() -> bytes:
    obj = _s("S13")  # peer and expert card unavailable
    obj["evidence_cards"][1]["findings"] = [{"finding_id": "F-PEER-9", "part": "peer_reference", "text": "Fictional leftover finding.", "direction": "context_only"}]
    return _bytes(obj)


def _i17() -> bytes:
    obj = _s("S01")
    obj["unexpected_field"] = "not part of version 1.0"
    return _bytes(obj)


def _timing_direction(obj: Obj, direction: str) -> None:
    obj["evidence_cards"][2]["findings"][0]["direction"] = direction
    a = obj["system_assessment"]
    ref = next(r for r in a["context_evidence"] if r["card_id"] == "CARD-TIMING")
    a["context_evidence"].remove(ref)
    a["contradicting_evidence" if direction == "contradicts_reviewer_reason" else "supporting_evidence"].append(ref)


def _i19() -> bytes:
    obj = _s("S23")  # reason category not_time_related
    _timing_direction(obj, "contradicts_reviewer_reason")
    return _bytes(obj)


def _i20() -> bytes:
    obj = _s("S22")  # no reason category
    _timing_direction(obj, "supports_reviewer_reason")
    return _bytes(obj)


def _i21() -> bytes:
    obj = _s("S25")  # reviewer record unavailable
    _timing_direction(obj, "contradicts_reviewer_reason")
    return _bytes(obj)


def _i24() -> bytes:
    obj = _s("S01")
    obj["reviewer_record"]["reason_category"] = "time_related"
    return _bytes(obj)


def _i25() -> bytes:
    obj = _s("S02")  # contradicted: the guideline finding is listed as contradicting evidence
    obj["evidence_cards"][0]["findings"][0]["direction"] = "supports_reviewer_reason"
    return _bytes(obj)


INVALID_FIXTURES: tuple[InvalidFixture, ...] = (
    InvalidFixture("I01", "Not JSON", ("S1",), "E1", lambda: b"This file is not JSON. Constructed demonstration fixture.\n"),
    InvalidFixture("I02", "Over 2 MiB", ("S1",), "E1", _i02, committed=False),
    InvalidFixture("I03", "Wrong format_id", ("S2",), "E1", lambda: _set("S01", ["format_id"], "some-other-format")),
    InvalidFixture("I04", "No dossier_format_version", ("S3",), "E2", lambda: _bytes({k: v for k, v in _s("S01").items() if k != "dossier_format_version"})),
    InvalidFixture("I05", "Version 2.0", ("S3",), "E3", lambda: _set("S01", ["dossier_format_version"], "2.0")),
    InvalidFixture("I06", "Missing system_assessment.provisional_outcome", ("S4",), "E4", _i06),
    InvalidFixture("I07", "Outcome 'rejected'", ("S4",), "E4", lambda: _set("S01", ["system_assessment", "provisional_outcome"], "rejected")),
    InvalidFixture("I08", "assessment_status is 'final'", ("C13",), "E5", lambda: _set("S01", ["system_assessment", "assessment_status"], "final")),
    InvalidFixture("I09", "supported with the guideline card unavailable", ("C6",), "E5", _i09),
    InvalidFixture("I10", "Peer finding with direction supports_reviewer_reason", ("C5",), "E5", _i10),
    InvalidFixture("I11", "Clause text changed, hash unchanged", ("C18",), "E5", _i11),
    InvalidFixture("I12", "version_not_found with clauses", ("C10",), "E5", _i12),
    InvalidFixture("I13", "rater_gender key inside a card", ("S8",), "E4", _i13),
    InvalidFixture("I14", "Card with empty cannot_establish", ("C3",), "E5", lambda: _set("S01", ["evidence_cards", 0, "cannot_establish"], [])),
    InvalidFixture("I15", "Two timing cards, no peer and expert card", ("C1",), "E5", _i15),
    InvalidFixture("I16", "Unavailable card that still has findings", ("C2",), "E5", _i16),
    InvalidFixture("I17", "Unknown key at version 1.0", ("S7",), "E4", _i17),
    InvalidFixture("I18", "Timestamp 2026-13-40", ("S6",), "E4", lambda: _set("S01", ["generated_at"], "2026-13-40T00:00:00Z")),
    InvalidFixture("I19", "Timing contradicts a reason that is not time related", ("C19",), "E5", _i19),
    InvalidFixture("I20", "Timing supports a reason with no category", ("C19",), "E5", _i20),
    InvalidFixture("I21", "Timing contradicts while the reviewer record is unavailable", ("C19",), "E5", _i21),
    InvalidFixture("I22", "human_decision key present", ("S9",), "E4", lambda: _set("S01", ["human_decision"], {"status": "pending"})),
    InvalidFixture("I23", "Action 'reject_annotation'", ("S4",), "E4", lambda: _set("S01", ["system_assessment", "recommended_human_action", "action"], "reject_annotation")),
    InvalidFixture("I24", "Reason category set, source null", ("C14",), "E5", _i24),
    InvalidFixture("I25", "Supporting finding listed in contradicting_evidence", ("C4",), "E5", _i25),
)


# ---------------------------------------------------------------- decision file samples


@dataclass(frozen=True)
class DecisionSample:
    decision_id: str
    sample_id: str  # D01 ... D15, or D15M for the matching partner of D15
    paired_dossier: str
    expected: str
    content: Callable[[], bytes]
    committed_in_bundle: bool = False


def dossier_bytes(sample_id: str) -> bytes:
    return serialise(sample(sample_id))


def s06_variant_bytes() -> bytes:
    """S06 with one character changed in the outcome summary. D06 carries the hash of the original S06."""
    obj = sample("S06")
    obj["system_assessment"]["outcome_summary"] = obj["system_assessment"]["outcome_summary"].replace("found.", "found!", 1)
    return serialise(obj)


def _decision(number: str, dossier_id: str, dossier_sha: str, decision: str, recorded_at: str, role: str = "qa_lead", rationale: str | None = None) -> Obj:
    return {
        "format_id": "annotation-autopsy-decision",
        "decision_format_version": "1.0",
        "decision_id": f"DEMO-DECISION-{number}",
        "dossier_id": dossier_id,
        "dossier_sha256": dossier_sha,
        "decision": decision,
        "recorded_at": recorded_at,
        "decided_by_role": role,
        "rationale": rationale,
        "data_provenance": {"kind": "constructed_demonstration", "statement": PROVENANCE_STATEMENT},
    }


def _for(sample_id: str, number: str, decision: str, recorded_at: str, **extra: Any) -> Obj:
    obj = sample(sample_id)
    return _decision(number, obj["dossier_id"], sha256_hex(serialise(obj)), decision, recorded_at, **extra)


def _d05() -> Obj:
    obj = sample("S05")
    compact = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")  # same content, other bytes
    return _decision("005", obj["dossier_id"], sha256_hex(compact), "uphold_reviewer_decision", "2026-01-16T09:00:00Z")


def _d07() -> Obj:
    return _decision("007", "DEMO-DOSSIER-999", sha256_hex(dossier_bytes("S01")), "uphold_reviewer_decision", "2026-01-16T09:00:00Z")


def _d08() -> Obj:
    return {**_for("S01", "008", "uphold_reviewer_decision", "2026-01-16T09:00:00Z"), "decision": "reject_annotation"}


def _d09() -> Obj:
    obj = _for("S01", "009", "uphold_reviewer_decision", "2026-01-16T09:00:00Z")
    del obj["recorded_at"]
    return obj


def _d10() -> Obj:
    obj = _for("S01", "010", "uphold_reviewer_decision", "2026-01-16T09:00:00Z")
    obj["dossier_sha256"] = obj["dossier_sha256"].upper()
    return obj


def _d15() -> Obj:
    obj = _for("S05", "015", "overturn_reviewer_decision", "2026-01-16T12:00:00Z")
    obj["dossier_sha256"] = sha256_hex(b"fictional bytes of an earlier version of this dossier")
    return obj


def _enc(build: Callable[[], Obj]) -> Callable[[], bytes]:
    return lambda: serialise(build())


DECISION_SAMPLES: tuple[DecisionSample, ...] = (
    DecisionSample("DEMO-DECISION-001", "D01", "S17", "current", _enc(lambda: _for("S17", "001", "uphold_reviewer_decision", "2026-01-16T09:00:00Z", rationale="Fictional rationale: clause 2.1 applies.")), True),
    DecisionSample("DEMO-DECISION-002", "D02", "S01", "current", _enc(lambda: _for("S01", "002", "overturn_reviewer_decision", "2026-01-16T10:00:00Z", role="reviewer")), True),
    DecisionSample("DEMO-DECISION-003", "D03", "S02", "current", _enc(lambda: _for("S02", "003", "need_more_information", "2026-01-17T09:00:00Z", role="project_manager")), True),
    DecisionSample("DEMO-DECISION-004", "D04", "S04", "current", _enc(lambda: _for("S04", "004", "refer_for_second_review", "2026-01-16T09:00:00Z", role="other")), True),
    DecisionSample("DEMO-DECISION-005", "D05", "S05", "not_applying", _enc(_d05)),
    DecisionSample("DEMO-DECISION-006", "D06", "S06-variant", "not_applying", _enc(lambda: _for("S06", "006", "uphold_reviewer_decision", "2026-01-16T09:00:00Z"))),
    DecisionSample("DEMO-DECISION-007", "D07", "S01", "ignored", _enc(_d07)),
    DecisionSample("DEMO-DECISION-008", "D08", "S01", "invalid", _enc(_d08)),
    DecisionSample("DEMO-DECISION-009", "D09", "S01", "invalid", _enc(_d09)),
    DecisionSample("DEMO-DECISION-010", "D10", "S01", "invalid", _enc(_d10)),
    DecisionSample("DEMO-DECISION-011", "D11", "S01", "history", _enc(lambda: _for("S01", "011", "uphold_reviewer_decision", "2026-01-16T08:00:00Z"))),
    DecisionSample("DEMO-DECISION-012", "D12", "S02", "ambiguous_with_D03", _enc(lambda: _for("S02", "012", "overturn_reviewer_decision", "2026-01-17T09:00:00Z"))),
    DecisionSample("DEMO-DECISION-013", "D13", "S02", "agrees_with_D03", _enc(lambda: _for("S02", "013", "need_more_information", "2026-01-17T09:00:00Z", role="reviewer"))),
    DecisionSample("DEMO-DECISION-014", "D14", "S01", "current_over_D02", _enc(lambda: _for("S01", "014", "need_more_information", "2026-01-16T11:00:00Z"))),
    DecisionSample("DEMO-DECISION-015", "D15", "S05", "not_applying", _enc(_d15)),
    DecisionSample("DEMO-DECISION-015M", "D15M", "S05", "current", _enc(lambda: _for("S05", "015M", "uphold_reviewer_decision", "2026-01-16T08:00:00Z"))),
)

DECISIONS_BY_ID: dict[str, DecisionSample] = {d.sample_id: d for d in DECISION_SAMPLES}


# ---------------------------------------------------------------- sample import results

ImportRaw = dict[str, Any]


def _file(role: str, name: str, status: str = "read", missing: list[str] | None = None, rejected: list[str] | None = None) -> Obj:
    return {"role": role, "name": name, "status": status, "missing_fields": missing or [], "rejected_columns": rejected or []}


def _submission(obj: Obj) -> Obj:
    """The import record of one sample, from its reviewer record. Samples without a review record have no class."""
    record, case = obj["reviewer_record"], obj["case"]
    status = {"available": "available", "ambiguous": "ambiguous"}.get(record["availability"], "unavailable")
    if record["reason_code"] == "qc_no_matching_record":
        status = "no_matching_record"
    decision_class = record["decision_class"]
    if status == "ambiguous":
        decision_class = "rejected"  # the matched review record's class; the join to an annotation is what is ambiguous
    return {
        "task_id": case["task_id"],
        "annotation_id": case["annotation_id"],
        "reviewer_decision": record["reviewer_decision"] if status != "ambiguous" else "rejected",
        "decision_class": decision_class,
        "qc_status": status,
        "reason_code": record["reason_code"] if status != "available" else None,
        "reviewed_at": record["reviewed_at"] if status == "available" else None,
        "guideline_version": record["guideline_version"] if status == "available" else None,
    }


def demo_import() -> ImportRaw:
    """The main demonstration import: one submission per sample, one accepted and one unmapped submission."""
    # S09 states that no sidecar was imported, so it belongs to the no-sidecar import only.
    subs = [_submission(sample(f"S{n:02d}")) for n in range(1, 26) if n != 9]
    subs.append({**_submission(sample("S01")), "task_id": "DEMO-T-090", "annotation_id": "DEMO-A-090", "reviewer_decision": "OK", "decision_class": "accepted"})
    subs.append({**_submission(sample("S01")), "task_id": "DEMO-T-091", "annotation_id": "DEMO-A-091", "reviewer_decision": "PENDING", "decision_class": None})
    return {
        "files": [
            _file("records", "demo_records.csv"),
            _file("sidecar", "demo_qc_sidecar.csv"),
            _file("guideline", "demo_safety_guideline_v1.md"),
            _file("manifest", "demo_guideline_manifest.json"),
            _file("decision_mapping", "demo_decision_mapping.csv"),
        ],
        "sidecar": {"status": "available", "reason_code": None},
        "guideline_versions": [
            {"requested_version": "1.0", "status": "found", "reason_code": None},
            {"requested_version": "2.0", "status": "version_not_found", "reason_code": "guideline_version_not_found"},
        ],
        "submissions": subs,
        "unmapped_values": [{"value": "PENDING", "row_count": 1, "submissions": [{"task_id": "DEMO-T-091", "annotation_id": "DEMO-A-091"}]}],
        "join_counts": {
            "joined": sum(1 for s in subs if s["qc_status"] == "available"),
            "ambiguous": sum(1 for s in subs if s["qc_status"] == "ambiguous"),
            "no_matching_record": sum(1 for s in subs if s["qc_status"] == "no_matching_record"),
        },
    }


def no_sidecar_import() -> ImportRaw:
    raw = demo_import()
    raw["submissions"].insert(8, _submission(sample("S09")))
    raw["files"][1].update(status="missing")
    raw["sidecar"] = {"status": "missing", "reason_code": "qc_sidecar_missing"}
    for s in raw["submissions"]:
        s.update(reviewer_decision=None, decision_class=None, qc_status="unavailable", reason_code="qc_sidecar_missing", reviewed_at=None, guideline_version=None)
    raw["unmapped_values"] = []
    raw["join_counts"] = {"joined": 0, "ambiguous": 0, "no_matching_record": 0}
    return raw


def ambiguous_import() -> ImportRaw:
    raw = demo_import()
    raw["submissions"] = [s for s in raw["submissions"] if s["qc_status"] == "ambiguous"]
    raw["unmapped_values"] = []
    raw["join_counts"] = {"joined": 0, "ambiguous": len(raw["submissions"]), "no_matching_record": 0}
    return raw


def missing_guideline_import() -> ImportRaw:
    raw = demo_import()
    raw["guideline_versions"] = [{"requested_version": "2.0", "status": "version_not_found", "reason_code": "guideline_version_not_found"}]
    return raw


def demographic_column_import() -> ImportRaw:
    raw = demo_import()
    raw["files"][0].update(status="rejected", rejected_columns=["worker_age_band"])
    raw["submissions"] = []
    raw["unmapped_values"] = []
    raw["join_counts"] = {"joined": 0, "ambiguous": 0, "no_matching_record": 0}
    return raw


IMPORT_RESULTS: dict[str, Callable[[], ImportRaw]] = {
    "demo": demo_import,
    "no-sidecar": no_sidecar_import,
    "ambiguous-join": ambiguous_import,
    "guideline-version-missing": missing_guideline_import,
    "demographic-column-rejected": demographic_column_import,
}
