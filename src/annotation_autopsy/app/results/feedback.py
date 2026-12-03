"""Flag outcome and evidence feedback submissions, the feedback list and rule review (app-results Requirement 4).

A submission is validated as a whole before anything is written: the flag must be in the loaded, validated watch
report; the outcome record and every feedback record must pass the Stage 6 strict models; the case's outcome history
plus the new record must pass the Stage 6 transition rules; feedback needs the outcome ``concern_not_supported``.
Record references are derived from the one-time submission key, so a repeated key writes nothing new. Writing happens
under the per-case lock, checking the lock before every write; on a failure the result lists the saved and unsaved
references, and resubmitting the same key writes only the unsaved ones. Records stay separate from dossiers and
decision files, and nothing here changes a rule.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, get_args

from annotation_autopsy.app.results.store import Store, StoreError, create_exclusive
from annotation_autopsy.watch.formats import EvidenceFeedback, Flag, FormatError, Outcome, OutcomeRecord, validate_record
from annotation_autopsy.watch.review import load_rule_records, outcome_history_problems

OUTCOMES: tuple[str, ...] = get_args(Outcome)  # the four Stage 6 outcomes, in the published order
FEEDBACK_OUTCOME = "concern_not_supported"  # the outcome that opens the Feedback_Box

PROJECT_LABEL = "annotation-autopsy-demonstration"
TASK_TYPE = "simulated_cohort"
QC_NAME = "Synthetic Reviewer"  # the store never holds a real name; pages show keyed references only


def _ref(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def case_ref_for(flag_ref: str) -> str:
    return _ref("aa.app.case", flag_ref)


@dataclass
class SubmissionResult:
    saved: list[str] = field(default_factory=list)
    already_saved: list[str] = field(default_factory=list)
    unsaved: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems and not self.unsaved


def build_records(flag: Flag, outcome: str, reason: str | None, person_ref: str, role: str, submission_key: str,
                  feedback: list[dict[str, str]], now: datetime) -> tuple[OutcomeRecord, list[EvidenceFeedback]]:
    """The records of one submission, validated with the Stage 6 models. Raises FormatError."""
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    case_ref = case_ref_for(flag.flag_ref)
    outcome_record = validate_record({
        "format_id": "annotation-autopsy-watch-flag-outcome", "format_version": "1.0",
        "outcome_ref": _ref("aa.app.outcome", submission_key), "investigation_case_ref": case_ref, "flag_ref": flag.flag_ref,
        "outcome": outcome, "person_role": role, "person_ref": person_ref, "recorded_at": stamp,
        "written_reason": reason or None, "correction_of_ref": None})
    records = []
    for item in feedback:
        evidence_ref = _ref("aa.app.evidence", f"flag/{flag.flag_ref}")
        records.append(validate_record({
            "format_id": "annotation-autopsy-watch-evidence-feedback", "format_version": "1.0",
            "feedback_ref": _ref("aa.app.feedback", submission_key, evidence_ref), "investigation_case_ref": case_ref,
            "evidence_ref": evidence_ref, "flag_ref": flag.flag_ref, "signal_code": flag.signal_code,
            "project_ref": _ref("aa.app.project", PROJECT_LABEL), "task_type": TASK_TYPE, "case_type": item["case_type"],
            "reason_category": item["reason_category"], "optional_note": item.get("note") or None,
            "qc_member_ref": person_ref, "qc_member_name": QC_NAME, "recorded_at": stamp}))
    return outcome_record, records


def submit(store: Store, flags: dict[str, Flag], flag_ref: str, outcome: str, reason: str | None, person_ref: str,
           role: str, submission_key: str, feedback: list[dict[str, str]]) -> SubmissionResult:
    result = SubmissionResult()
    flag = flags.get(flag_ref)
    if flag is None:
        result.problems.append("the flag is not in the validated watch report")
        return result
    if feedback and outcome != "concern_not_supported":
        result.problems.append("feedback is recorded only with the outcome concern not supported")
        return result
    if not submission_key or len(submission_key) < 16:
        result.problems.append("the submission key is missing")
        return result
    try:
        outcome_record, feedback_records = build_records(flag, outcome, reason, person_ref, role, submission_key, feedback, store.now())
    except FormatError as error:
        result.problems.append("record check: " + "; ".join(error.issues))
        return result
    try:
        with store.acquire(outcome_record.investigation_case_ref) as lock:
            history = [OutcomeRecord.model_validate(r) for r in store.read_folder("outcomes")
                       if r.get("investigation_case_ref") == outcome_record.investigation_case_ref]
            known = {r.outcome_ref for r in history}
            if outcome_record.outcome_ref not in known:
                problems = outcome_history_problems([*history, outcome_record])
                if problems:
                    result.problems.extend(problems)
                    return result
            plan = [("outcomes", outcome_record.outcome_ref, outcome_record)] + \
                   [("feedback", f.feedback_ref, f) for f in feedback_records]
            for folder, ref, record in plan:
                path = store.root / folder / f"{ref}.json"
                if path.exists():
                    result.already_saved.append(ref)
                    continue
                try:
                    lock.ensure()
                    create_exclusive(path, record.model_dump(mode="json"))
                    result.saved.append(ref)
                except (StoreError, OSError):
                    result.unsaved.extend(r for _, r, _ in plan if r not in result.saved and r not in result.already_saved)
                    break
            store.log("write", result.saved)
    except StoreError as error:
        result.problems.append(str(error))
    return result


def feedback_list(store: Store) -> list[EvidenceFeedback]:
    """Every feedback record, read after the access log; pages show keyed references only, never names."""
    return [EvidenceFeedback.model_validate(r) for r in store.read_folder("feedback")]


def rule_review(store: Store) -> dict[str, Any]:
    """Three separate sections. Rule use stays unavailable: no Rule_Use_Record format exists."""
    feedback = feedback_list(store)
    counts = Counter((f.signal_code, f.project_ref[:12], f.task_type) for f in feedback)
    store.check()
    names = [p.stem for folder in ("rule_proposals", "rule_changes", "rule_declines", "rule_reversals")
             for p in (store.root / folder).glob("*.json")]
    store.log("read", names)
    records = load_rule_records(store.root)
    return {"feedback": dict(counts), "rule_groups": {k: dict(v) for k, v in records.groups.items()},
            "status": dict(Counter(records.status.values())), "rule_use": "unavailable"}
