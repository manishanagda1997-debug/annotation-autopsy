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
from annotation_autopsy.watch.formats import FINAL_OUTCOMES, EvidenceFeedback, Flag, FormatError, Outcome, OutcomeRecord, validate_record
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
    notice_keys: list[str] = field(default_factory=list)  # results-catalogue keys shown with the problems

    @property
    def ok(self) -> bool:
        return not self.problems and not self.unsaved and not self.notice_keys


def build_records(flag: Flag, outcome: str, reason: str | None, person_ref: str, role: str, submission_key: str,
                  feedback: list[dict[str, str]], now: datetime,
                  correction_of_ref: str | None = None) -> tuple[OutcomeRecord, list[EvidenceFeedback]]:
    """The records of one submission, validated with the Stage 6 models. Raises FormatError."""
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    case_ref = case_ref_for(flag.flag_ref)
    outcome_record = validate_record({
        "format_id": "annotation-autopsy-watch-flag-outcome", "format_version": "1.0",
        "outcome_ref": _ref("aa.app.outcome", submission_key), "investigation_case_ref": case_ref, "flag_ref": flag.flag_ref,
        "outcome": outcome, "person_role": role, "person_ref": person_ref, "recorded_at": stamp,
        "written_reason": reason or None, "correction_of_ref": correction_of_ref})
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


class HistoryError(ValueError):
    """An outcome history that cannot be put in a trustworthy order. The message names the problem, never a value."""


def in_append_order(history: list[OutcomeRecord]) -> list[OutcomeRecord]:
    """One case's outcome records in the order they were made.

    Files are named by reference, so reading a folder gives no order. The order guarantees: an earlier ``recorded_at``
    comes first; in the same second ``under_investigation`` comes before a final outcome; and every correction comes
    after the record it corrects, through whole chains of corrections, whatever their timestamps share. Unrelated records
    with the same time and kind are ordered by reference, so the result never depends on the file order. A duplicate
    reference, a correction of an unknown record, a correction dated before the record it corrects, or a loop of
    corrections raises HistoryError instead of producing a misleading history.
    """
    import heapq

    by_ref: dict[str, OutcomeRecord] = {}
    for record in history:
        if record.outcome_ref in by_ref:
            raise HistoryError("two outcome records share one reference")
        by_ref[record.outcome_ref] = record
    children: dict[str, list[str]] = {ref: [] for ref in by_ref}
    waiting: dict[str, int] = {ref: 0 for ref in by_ref}
    for record in history:
        parent_ref = record.correction_of_ref
        if parent_ref is None:
            continue
        parent = by_ref.get(parent_ref)
        if parent is None:
            raise HistoryError("a correction refers to an outcome record that does not exist")
        if record.recorded_at < parent.recorded_at:
            raise HistoryError("a correction is dated before the outcome record it corrects")
        children[parent_ref].append(record.outcome_ref)
        waiting[record.outcome_ref] += 1

    def key(ref: str) -> tuple[str, bool, str]:
        record = by_ref[ref]
        return (record.recorded_at, record.outcome != "under_investigation", ref)

    ready = [key(ref) for ref, count in waiting.items() if count == 0]
    heapq.heapify(ready)
    ordered: list[OutcomeRecord] = []
    while ready:
        ref = heapq.heappop(ready)[2]
        ordered.append(by_ref[ref])
        for child in children[ref]:
            waiting[child] -= 1
            if waiting[child] == 0:
                heapq.heappush(ready, key(child))
    if len(ordered) != len(history):
        raise HistoryError("the corrections form a loop")
    return ordered


def submit(store: Store, flags: dict[str, Flag], flag_ref: str, outcome: str, reason: str | None, person_ref: str,
           role: str, submission_key: str, feedback: list[dict[str, str]], correction: bool = False) -> SubmissionResult:
    """Record one outcome (and its feedback). A correction is a new record that refers to the latest valid outcome."""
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
            try:
                history = in_append_order([OutcomeRecord.model_validate(r) for r in store.read_folder("outcomes")
                                           if r.get("investigation_case_ref") == outcome_record.investigation_case_ref])
            except HistoryError as error:
                result.problems.append(f"outcome history: {error}")
                return result
            known = {r.outcome_ref for r in history}
            if outcome_record.outcome_ref not in known:
                if correction:
                    if not history:
                        result.notice_keys.append("results.outcome.problem.nothing_to_correct")
                        return result
                    try:
                        outcome_record, feedback_records = build_records(flag, outcome, reason, person_ref, role, submission_key,
                                                                         feedback, store.now(), history[-1].outcome_ref)
                    except FormatError as error:
                        result.problems.append("record check: " + "; ".join(error.issues))
                        return result
                elif history and history[-1].outcome in FINAL_OUTCOMES and not outcome_history_problems(history):
                    result.notice_keys.append("results.outcome.problem.final_exists")
                    return result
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
