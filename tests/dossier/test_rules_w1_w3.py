"""Task 2.9: warnings W1 to W3."""

from __future__ import annotations

from pathlib import Path

from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE, sha256_hex, with_changes, without
from tests.support.dossier_tools import codes, run, valid

CLAUSE = ["evidence_cards", 0, "detail", "clauses", 0]


def guideline_lines(path: Path = DEMO_GUIDELINE) -> list[str]:
    return path.read_text(encoding="utf-8").split("\n")


def edited_clause(obj: dict, suffix: str = " (edited)") -> dict:
    """The clause text changed together with its hash, so only the comparison with the file can notice."""
    text = obj["evidence_cards"][0]["detail"]["clauses"][0]["text"] + suffix
    return with_changes(with_changes(obj, [*CLAUSE, "text"], text), [*CLAUSE, "text_sha256"], sha256_hex(text.encode("utf-8")))


# ---------------------------------------------------------------- W1


def test_W1_newer_minor_adds_notice_N1() -> None:
    result = run(with_changes(valid(), ["dossier_format_version"], "1.1"))
    assert result.ok and result.notices == ("N1",)
    assert [i.code for i in result.warnings] == ["W1"] and "newer minor version" in result.warnings[0].message


def test_W1_equal_minor_adds_no_notice() -> None:
    result = run(valid())
    assert result.notices == () and "W1" not in codes(result)


# ---------------------------------------------------------------- W2


def test_W2_warns_when_clause_text_differs_from_file_lines() -> None:  # S19
    result = run(edited_clause(valid()), guideline_lookup=lambda version: guideline_lines())
    assert result.ok and result.dossier is not None  # a warning does not refuse the dossier
    assert codes(result) == ["W2"] and result.warnings[0].severity == "warning"
    assert "differs from the guideline file" in result.warnings[0].message and result.warnings[0].plain_path.endswith("clauses, item 1")


def test_W2_no_warning_when_text_matches() -> None:
    assert codes(run(valid(), guideline_lookup=lambda version: guideline_lines())) == []


def test_W2_no_warning_when_the_guideline_file_is_unavailable() -> None:
    assert codes(run(edited_clause(valid()), guideline_lookup=lambda version: None)) == []
    assert codes(run(edited_clause(valid()))) == []


def test_W2_normalises_line_endings_before_comparing() -> None:
    crlf = [line + "\r" for line in guideline_lines()]
    assert codes(run(valid(), guideline_lookup=lambda version: crlf)) == []


def test_W2_warns_when_the_line_range_is_outside_the_file() -> None:
    short = guideline_lines()[:5]
    result = run(valid(), guideline_lookup=lambda version: short)
    assert codes(result) == ["W2"] and "outside the guideline file" in result.warnings[0].message


def test_W2_asks_the_lookup_for_the_resolved_version_only() -> None:
    asked: list[str] = []
    run(valid(), guideline_lookup=lambda version: asked.append(version) or guideline_lines())
    assert asked == ["1.0"]


# ---------------------------------------------------------------- W3

OPTIONAL = {
    "notes": (["notes"], ["Fictional note."]),
    "case, worker_ref": (["case", "worker_ref"], "worker-demo-01"),
    "case, task_type": (["case", "task_type"], "demo_safety_rating"),
    "guideline_ref, source_file_sha256": (["guideline_ref", "source_file_sha256"], None),
    "reviewer_record, ambiguous_match_count": (["reviewer_record", "ambiguous_match_count"], 2),
    "evidence_cards, item 1, detail, clauses, item 1, source_tag": ([*CLAUSE, "source_tag"], "DICES-based"),
}


def complete() -> dict:
    obj = valid()
    for path, value in OPTIONAL.values():
        obj = with_changes(obj, path, value)
    return obj


def test_W3_reports_each_absent_optional_field() -> None:
    for name, (path, _value) in OPTIONAL.items():
        obj = complete()
        parent = obj
        for key in path[:-1]:
            parent = parent[key]
        del parent[path[-1]]
        result = run(obj)
        assert result.ok and result.absent_optional_fields == (name,), name


def test_W3_reports_nothing_when_all_optional_fields_are_present() -> None:
    result = run(complete())
    assert result.ok and result.absent_optional_fields == ()


def test_W3_reports_the_fields_the_builder_leaves_out() -> None:
    assert run(valid()).absent_optional_fields == ("notes", "reviewer_record, ambiguous_match_count")


def test_W3_is_not_an_error_and_leaves_the_issue_list_empty() -> None:
    result = run(without(valid(), ["case", "task_type"]))
    assert result.ok and result.issues == () and "case, task_type" in result.absent_optional_fields
