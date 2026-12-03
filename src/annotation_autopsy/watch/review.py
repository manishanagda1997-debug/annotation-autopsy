"""Flag outcomes, evidence feedback and rule records (design section 4.5; Requirements 10 and 11).

Outcomes are append-only and never chosen automatically. Every new flag starts at ``awaiting_human_outcome``; any
outcome may follow it, ``under_investigation`` may move to a final outcome, a final outcome is never overwritten, and
a correction is a new record with a written reason that refers to the latest valid record. ``concern_not_supported``
means the evidence does not support the concern; it never means that AI was never used. A confirmed-AI-use finding is
a separate documented human finding outside the flag outcome, and no Stage 6 record holds one.

Feedback is valid only when its case's current outcome is ``concern_not_supported``. A rule-change proposal opens only
with at least five distinct investigation cases and two distinct QC member references for the same signal and scope.
Approval and non-approval are separate rule-change and rule-decline records; reversals point to a rule change.
Feedback never changes a rule. ``load_rule_records`` validates a folder of rule records and every reference.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from annotation_autopsy.watch.formats import (
    FINAL_OUTCOMES, EvidenceFeedback, FormatError, OutcomeRecord, RuleChange, RuleDecline, RuleProposal, RuleReversal,
    validate_record,
)

INITIAL_STATUS = "awaiting_human_outcome"
CONCERN_NOT_SUPPORTED_MEANING = ("Concern not supported means the evidence does not support the concern. It does not "
                                 "mean that AI was never used.")
CONFIRMED_AI_USE_NOTE = ("A confirmed-AI-use finding is a separate documented human finding with supporting evidence, "
                         "outside the flag outcome.")
MIN_CASES, MIN_QC_MEMBERS = 5, 2


class ReviewError(ValueError):
    """A review record breaks a rule. The message names the rule and record position, never a value."""


# ---------------------------------------------------------------- outcomes

def outcome_history_problems(records: Sequence[OutcomeRecord]) -> list[str]:
    """Check one investigation case's outcome records in their given (append) order."""
    problems: list[str] = []
    state, latest = INITIAL_STATUS, None
    for position, record in enumerate(records, start=1):
        if record.correction_of_ref is not None:
            if latest is None or record.correction_of_ref != latest:
                problems.append(f"record {position}: a correction must refer to the latest valid outcome")
                continue
        elif state in FINAL_OUTCOMES:
            problems.append(f"record {position}: a final outcome cannot be overwritten or changed directly")
            continue
        elif state == "under_investigation" and record.outcome == "under_investigation":
            problems.append(f"record {position}: under investigation can only move to a final outcome")
            continue
        state, latest = record.outcome, record.outcome_ref
    if len({r.investigation_case_ref for r in records}) > 1:
        problems.append("records belong to more than one investigation case")
    return problems


def current_outcome(records: Sequence[OutcomeRecord]) -> str:
    """The latest valid outcome, or ``awaiting_human_outcome``. Raises ReviewError on an invalid history."""
    problems = outcome_history_problems(records)
    if problems:
        raise ReviewError("; ".join(problems))
    return records[-1].outcome if records else INITIAL_STATUS


# ---------------------------------------------------------------- feedback and proposals

def feedback_problems(feedback: EvidenceFeedback, case_outcomes: dict[str, Sequence[OutcomeRecord]]) -> list[str]:
    history = case_outcomes.get(feedback.investigation_case_ref, [])
    try:
        outcome = current_outcome(history)
    except ReviewError:
        return ["the case outcome history is invalid"]
    return [] if outcome == "concern_not_supported" else ["feedback needs a case outcome of concern_not_supported"]


@dataclass(frozen=True)
class SupportCount:
    distinct_cases: int
    distinct_qc_members: int

    @property
    def opens_proposal(self) -> bool:
        return self.distinct_cases >= MIN_CASES and self.distinct_qc_members >= MIN_QC_MEMBERS


def support_count(feedback: Iterable[EvidenceFeedback], signal_code: str, project_ref: str, task_type: str) -> SupportCount:
    """Distinct cases and QC members among feedback for one signal and scope; each counted once."""
    matching = [f for f in feedback if (f.signal_code, f.project_ref, f.task_type) == (signal_code, project_ref, task_type)]
    return SupportCount(len({f.investigation_case_ref for f in matching}), len({f.qc_member_ref for f in matching}))


def proposal_problems(proposal: RuleProposal, feedback: Sequence[EvidenceFeedback]) -> list[str]:
    by_ref = {f.feedback_ref: f for f in feedback}
    problems = []
    support = [by_ref.get(ref) for ref in proposal.supporting_feedback_refs]
    if any(f is None for f in support):
        return ["a supporting feedback reference does not exist"]
    if any((f.signal_code, f.project_ref, f.task_type) != (proposal.signal_code, proposal.project_ref, proposal.task_type)
           for f in support):
        problems.append("all supporting feedback must use the proposal's signal and scope")
    count = SupportCount(len({f.investigation_case_ref for f in support}), len({f.qc_member_ref for f in support}))
    if not count.opens_proposal:
        problems.append("a proposal needs five distinct cases and two distinct QC members")
    if (count.distinct_cases, count.distinct_qc_members) != (proposal.distinct_case_count, proposal.distinct_qc_member_count):
        problems.append("the recorded distinct counts differ from the supporting feedback")
    return problems


def change_problems(change: RuleChange, proposal: RuleProposal) -> list[str]:
    """Approval rules. The check entries are inspected for presence and completeness; no check is run."""
    problems = []
    if change.proposal_ref != proposal.proposal_ref:
        problems.append("the change refers to another proposal")
    if change.approver_ref == proposal.proposer_ref:
        problems.append("the approver must differ from the proposer")
    if proposal.simulated_check_entry is None or proposal.fresh_evidence_entry is None:
        problems.append("the simulated-check and fresh-evidence entries must both be present")
    copied = ("change_kind", "signal_code", "project_ref", "task_type", "previous_rule_version")
    if any(getattr(change, name) != getattr(proposal, name) for name in copied) \
            or change.new_rule_version != proposal.proposed_rule_version:
        problems.append("the change must copy the proposal's kind, signal, scope and rule versions")
    return problems


# ---------------------------------------------------------------- rule-record folder

FOLDERS = {"rule_proposals": RuleProposal, "rule_changes": RuleChange, "rule_declines": RuleDecline,
           "rule_reversals": RuleReversal}
REF_FIELD = {RuleProposal: "proposal_ref", RuleChange: "change_ref", RuleDecline: "decline_ref", RuleReversal: "reversal_ref"}


class RuleRecordError(RuntimeError):
    """A rule-record folder fails a check. The message names the file and check only, never record content."""

    def __init__(self, file: str, check: str) -> None:
        self.file, self.check = file, check
        super().__init__(f"{file}: {check}")


@dataclass
class RuleRecords:
    proposals: dict[str, RuleProposal] = field(default_factory=dict)
    changes: dict[str, RuleChange] = field(default_factory=dict)
    declines: dict[str, RuleDecline] = field(default_factory=dict)
    reversals: dict[str, RuleReversal] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)  # proposal_ref -> proposed, approved or not_approved
    groups: dict[tuple[str, str, str], Counter] = field(default_factory=dict)  # (signal, project, task type) -> counts


def load_rule_records(root: Path) -> RuleRecords:
    """Read ``rule_proposals/``, ``rule_changes/``, ``rule_declines/`` and ``rule_reversals/`` under ``root``.

    Every file must be ``<ref>.json``, parse with its strict model and match its folder; every reference must resolve.
    Each proposal gets a derived status, and counts are grouped by signal, project and task type (reversals take the
    grouping of the change they reverse). Stage 11 runs its store checks and access logging before calling this.
    """
    out = RuleRecords()
    targets = {"rule_proposals": out.proposals, "rule_changes": out.changes, "rule_declines": out.declines,
               "rule_reversals": out.reversals}
    for folder, model in FOLDERS.items():
        path = root / folder
        if not path.is_dir():
            raise RuleRecordError(folder, "folder missing")
        for file in sorted(path.iterdir()):
            name = f"{folder}/{file.name}"
            if not file.is_file() or file.suffix != ".json":
                raise RuleRecordError(name, "not a record file")
            try:
                record = validate_record(json.loads(file.read_text(encoding="utf-8")))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                raise RuleRecordError(name, "unreadable or not JSON") from None
            except FormatError as error:
                raise RuleRecordError(name, "format: " + "; ".join(error.issues)) from None
            if not isinstance(record, model):
                raise RuleRecordError(name, "record type does not match its folder")
            ref = getattr(record, REF_FIELD[model])
            if file.stem != ref:
                raise RuleRecordError(name, "file name differs from the record reference")
            targets[folder][ref] = record
    decided: Counter = Counter()
    for ref, change in out.changes.items():
        proposal = out.proposals.get(change.proposal_ref)
        if proposal is None:
            raise RuleRecordError(f"rule_changes/{ref}.json", "refers to a missing proposal")
        problems = change_problems(change, proposal)
        if problems:
            raise RuleRecordError(f"rule_changes/{ref}.json", "; ".join(problems))
        decided[change.proposal_ref] += 1
    for ref, decline in out.declines.items():
        if decline.proposal_ref not in out.proposals:
            raise RuleRecordError(f"rule_declines/{ref}.json", "refers to a missing proposal")
        decided[decline.proposal_ref] += 1
    for proposal_ref, count in decided.items():
        if count > 1:
            raise RuleRecordError(f"rule_proposals/{proposal_ref}.json", "has more than one decision")
    reversed_changes: Counter = Counter(r.change_ref for r in out.reversals.values())
    for ref, reversal in out.reversals.items():
        if reversal.change_ref not in out.changes:
            raise RuleRecordError(f"rule_reversals/{ref}.json", "refers to a missing rule change")
        if reversed_changes[reversal.change_ref] > 1:
            raise RuleRecordError(f"rule_reversals/{ref}.json", "the rule change is reversed more than once")
    approved = {c.proposal_ref for c in out.changes.values()}
    declined = {d.proposal_ref for d in out.declines.values()}
    for ref, proposal in out.proposals.items():
        out.status[ref] = "approved" if ref in approved else "not_approved" if ref in declined else "proposed"
        key = (proposal.signal_code, proposal.project_ref, proposal.task_type)
        out.groups.setdefault(key, Counter())[out.status[ref]] += 1
    for change in out.changes.values():
        out.groups[(change.signal_code, change.project_ref, change.task_type)][f"change:{change.change_kind}"] += 1
    for reversal in out.reversals.values():
        change = out.changes[reversal.change_ref]
        out.groups[(change.signal_code, change.project_ref, change.task_type)]["reversed"] += 1
    return out
