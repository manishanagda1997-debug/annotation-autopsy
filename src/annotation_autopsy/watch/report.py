"""Build the Stage 6 watch report files (design sections 4 and 5; Requirements 1, 12.10, 14 and 16).

``generate`` verifies the Stage 5 inputs, builds coverage, pattern flags, the unavailable model-match status and the
constructed observations, validates every record, and returns the four files as bytes. ``write_outputs`` writes them
under ``results/watch_report/`` through temporary files and atomic renames, only after everything validated; a failure
writes nothing. JSON is UTF-8, sorted keys, two-space indentation and a final newline. Apart from HMAC references and
the manifest's generated-file hashes, the files do not depend on the salt.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from annotation_autopsy.watch.coverage import DISCLOSURE_REVIEW, build_coverage
from annotation_autopsy.watch.formats import (
    LIMITATION_STATEMENT, ActivationRecord, Limitations, Manifest, ReleaseEvidence, ServiceList, SourceEntry, SourceManifest,
    TaskSwitches, WatchReport, validate_record,
)
from annotation_autopsy.watch.identity import References
from annotation_autopsy.watch.input import read_stage5_inputs
from annotation_autopsy.watch.messages import STAGE5_LIMITS
from annotation_autopsy.watch.model_match import evaluate
from annotation_autopsy.watch.observations import FocusNotification, ProjectModes, build_observations, service_list_sha256
from annotation_autopsy.watch.patterns import build_pattern_flags

OUTPUT_DIR = Path("results") / "watch_report"
FILES = ("watch_report.json", "readable_summary.md", "constructed_observations.json", "manifest.json")


def dumps(data: Any) -> bytes:  # noqa: ANN401
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _constructed(refs: References, created_at: str):  # noqa: ANN202
    """The constructed demonstration examples: invented events, never observed from any person."""
    c = lambda name: refs.ref("constructed", name)  # noqa: E731
    entries = [{"service_id": "constructed-service-a", "domain": "service-a.example", "disclosed_at": created_at}]
    draft = ServiceList(format_id="annotation-autopsy-watch-service-list", format_version="1.0", list_version="constructed-w1",
                        published_at=created_at, list_sha256="0" * 64, entries=entries)
    service_list = ServiceList.model_validate({**draft.model_dump(), "list_sha256": service_list_sha256(draft)})
    modes = ProjectModes()
    for mode in ("focus_mode", "ai_tool_mode"):
        evidence = ReleaseEvidence.model_validate({
            "format_id": "annotation-autopsy-watch-release-evidence", "format_version": "1.0",
            "release_evidence_ref": c(f"release-evidence/{mode}"), "project_ref": c("project"), "mode": mode,
            "privacy_assessment_result": "Constructed example only.", "notice_version": "constructed-n1",
            "notice_given_at": created_at, "consultation_ref": c("consultation"), "consultation_not_done_reason": None,
            "retention_duration": "p30d", "jurisdiction": "constructed", "international_transfer_applies": "no",
            "international_transfer_assessment_ref": None,
            **{name: c(name) for name in ("lawful_basis_ref", "purpose_ref", "necessity_and_proportionality_ref",
                                          "less_intrusive_options_ref", "privacy_assessment_ref", "controller_processor_roles_ref",
                                          "processing_agreements_ref", "deletion_procedure_ref", "access_controls_ref",
                                          "export_controls_ref", "legal_review_ref", "data_rights_route_ref",
                                          "challenge_route_ref", "complaint_route_ref")}})
        modes.enable(ActivationRecord(format_id="annotation-autopsy-watch-activation", format_version="1.0",
                                      project_ref=c("project"), mode=mode, activating_owner_ref=c("owner"),
                                      activated_at=created_at, notice_version="constructed-n1",
                                      release_evidence_ref=c(f"release-evidence/{mode}")), evidence)
    switches = [TaskSwitches(format_id="annotation-autopsy-watch-task-switches", format_version="1.0",
                             task_ref=refs.ref("task", "constructed/task-2"), ai_tools_part_of_task="true",
                             copy_paste_expected="unknown", outside_editor_allowed="false")]
    focus = [FocusNotification("constructed-focus-1", "constructed/task-1", "document_hidden", created_at, created_at, 42000, True),
             FocusNotification("constructed-focus-2", "constructed/task-1", "window_blur", created_at, created_at, 42000, True),
             FocusNotification("constructed-focus-3", None, "window_blur", created_at, created_at, 9000, False)]
    services = [{"example_id": "constructed-service-1", "task_id": "constructed/task-2", "service_id": "constructed-service-a",
                 "observed_at": created_at, "duration_ms": 15000, "list_version": service_list.list_version,
                 "list_sha256": service_list.list_sha256}]
    pastes = [{"example_id": "constructed-paste-1", "task_id": "constructed/task-1", "observed_at": created_at,
               "character_count_before": 120, "character_count_after": 480}]
    return build_observations(focus=focus, services=services, pastes=pastes, service_list=service_list, switches=switches,
                              refs=refs, modes=modes)


def summary_markdown(report: WatchReport) -> bytes:
    lines = ["# Annotator watch report (constructed demonstration)", "", report.limitations.statement, "",
             f"Rules version: {report.source_manifest.rules_version}. Salt version: {report.salt_version}.", "",
             "## Flagged simulated annotators", ""]
    for entry in report.annotator_reports:
        codes = ", ".join(f.signal_code or "model match" for f in entry.flags)
        lines.append(f"- `{entry.annotator_ref}`: {len(entry.flags)} flag(s) ({codes}); every flag awaits a human outcome.")
    lines += ["", "## Coverage", ""]
    for record in report.dataset_coverage:
        lines.append(f"- {record.dataset_code} {record.cohort_code or ''}: individual status {record.individual_status}"
                     f" ({record.reason_code}).".replace("  ", " "))
    lines += ["", f"Model match: {report.model_match_availability.status} ({report.model_match_availability.reason}).", "",
              "## Limits", "", *[f"- {line}" for line in report.limitations.stage5_limits], ""]
    return "\n".join(lines).encode("utf-8")


def generate(root: Path, refs: References, now: Callable[[], datetime] = _now,
             review: dict[str, Any] = DISCLOSURE_REVIEW) -> dict[str, bytes]:
    """Every output file as bytes, fully validated. Raises on any failed check; nothing is written here."""
    created_at = now().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    inputs = read_stage5_inputs(root)
    coverage = build_coverage(inputs, review)
    patterns = build_pattern_flags(inputs.predictions, refs, inputs.rules_version)
    availability, model_flags = evaluate(None, refs)  # no score input meets the contract: unavailable, no flag
    assert not model_flags
    report = WatchReport(
        format_id="annotation-autopsy-watch-report", format_version="1.0",
        report_ref=refs.ref("report", f"watch-report/{created_at}"), salt_version=refs.salt_version, created_at=created_at,
        provenance="constructed_demonstration",
        source_manifest=SourceManifest(sources=[SourceEntry(name=n, sha256=s) for n, s in sorted(inputs.sources.items())],
                                       rules_version=inputs.rules_version, evaluation_chain_ref=inputs.evaluation_chain_ref),
        dataset_coverage=[patterns.simulation_coverage, *coverage], annotator_reports=patterns.annotator_reports,
        model_match_availability=availability, limitations=Limitations(statement=LIMITATION_STATEMENT, stage5_limits=STAGE5_LIMITS))
    observations = _constructed(refs, created_at)
    files = {"watch_report.json": dumps(report.model_dump(mode="json")), "readable_summary.md": summary_markdown(report),
             "constructed_observations.json": dumps(observations.model_dump(mode="json"))}
    for name in ("watch_report.json", "constructed_observations.json"):
        validate_record(json.loads(files[name]))  # the written bytes validate, not only the objects
    manifest = Manifest(format_id="annotation-autopsy-watch-manifest", format_version="1.0", created_at=created_at,
                        files=[{"name": n, "sha256": hashlib.sha256(files[n]).hexdigest(),
                                "provenance": "constructed_example" if n == "constructed_observations.json" else "constructed_demonstration"}
                               for n in sorted(files)],
                        sources=[SourceEntry(name=n, sha256=s) for n, s in sorted(inputs.sources.items())])
    files["manifest.json"] = dumps(manifest.model_dump(mode="json"))
    return files


def write_outputs(root: Path, files: dict[str, bytes]) -> list[Path]:
    """Write all files under ``results/watch_report/`` with temporary files and atomic renames."""
    if set(files) != set(FILES):
        raise ValueError("unexpected output file set")
    out = root / OUTPUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    temps = []
    try:
        for name in FILES:
            temp = out / f".{name}.tmp"
            temp.write_bytes(files[name])
            temps.append((temp, out / name))
        for temp, final in temps:
            os.replace(temp, final)
    finally:
        for temp, _ in temps:
            if temp.exists():
                temp.unlink()
    return [final for _, final in temps]
