"""Task 2.1: issue model and plain-language messages."""

from __future__ import annotations

from annotation_autopsy.report.constructed_samples import with_changes
from annotation_autopsy.report.dossier_validate import Issue, plain_path
from tests.support.dossier_tools import codes, run, valid


def test_the_builder_dossier_has_no_issue_at_all() -> None:
    result = run(valid())
    assert result.issues == () and result.ok and result.dossier is not None


def test_issue_path_is_rendered_in_plain_words() -> None:
    assert plain_path(("system_assessment", "provisional_outcome")) == "system_assessment, provisional_outcome"
    assert plain_path(("evidence_cards", 0, "detail")) == "evidence_cards, item 1, detail"
    assert plain_path(()) == "the file"
    assert Issue("S4", ("case", "task_id"), "x").plain_path == "case, task_id"


def test_issues_are_sorted_by_rule_then_document_order() -> None:
    obj = with_changes(valid(), ["generated_at"], "2026-13-40T00:00:00Z")  # S6, first in the document
    obj = with_changes(obj, ["case", "task_id"], "bad id!")  # S5
    obj = with_changes(obj, ["system_assessment", "provisional_outcome"], "rejected")  # S4, last in the document
    obj = with_changes(obj, ["case", "annotation_id"], 5)  # S4, earlier than the outcome
    result = run(obj)
    assert codes(result) == ["S4", "S4", "S5", "S6"]
    s4_paths = [issue.plain_path for issue in result.issues if issue.code == "S4"]
    assert s4_paths == ["case, annotation_id", "system_assessment, provisional_outcome"]


def test_same_input_gives_identical_issue_list() -> None:
    obj = with_changes(valid(), ["case", "task_id"], "bad id!")
    assert run(obj).issues == run(obj).issues


def test_issue_messages_name_no_person() -> None:
    obj = with_changes(valid(), ["reviewer_record", "reviewer_id"], "Jane Smith " * 20)
    obj = with_changes(obj, ["case", "worker_ref"], "Worker Name With Spaces")
    obj = with_changes(obj, ["reviewer_record", "reviewer_reason"], 12345)
    messages = " ".join(issue.message for issue in run(obj).issues)
    assert messages
    assert "Jane" not in messages and "Worker Name" not in messages
    assert "misconduct" not in messages.lower() and "cheat" not in messages.lower()


def test_a_refused_dossier_carries_no_parsed_content() -> None:
    result = run(with_changes(valid(), ["case", "task_id"], "bad id!"))
    assert result.dossier is None and not result.ok
