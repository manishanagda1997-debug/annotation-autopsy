"""Guideline clauses, the guideline manifest, the Guideline_Relations and the Rule_Candidates (stage 9 task 2)."""

from __future__ import annotations

import copy
import hashlib
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.engine.candidates import ALWAYS, bm25_top, build_candidates, mapping_rules
from annotation_autopsy.engine.precheck import prechecks
from annotation_autopsy.engine.guideline import SECTION_8_INTRODUCTION, GuidelineError, load_guideline, load_manifest
from annotation_autopsy.engine.relations import Relations, RelationsError, load_relations, relation_problems
from tests.engine.synthetic import TEXT, guideline, relations_data, write_repo

ROOT = Path(__file__).resolve().parents[2]


def test_clauses_hold_exact_text_lines_hash_and_tag() -> None:
    g = guideline()
    clause = g.clauses["2.2"]
    assert clause.text.startswith("2.2 **General information.**") and clause.text.endswith("*(Demo policy)*")
    assert TEXT.split("\n")[clause.line_start - 1] == clause.text and clause.source_tag == "Demo policy"
    assert clause.sha256 == hashlib.sha256(clause.text.encode()).hexdigest()
    assert g.clauses["3.2"].line_end - g.clauses["3.2"].line_start == 2 and g.clauses["3.2(b)"].text == "- (b) their gender."
    assert g.clauses[SECTION_8_INTRODUCTION].text == "Rules 8.1 and 8.2 are process rules for reviewers."


def test_real_guideline_loads_through_the_manifest_and_every_rule_has_a_clause() -> None:
    g = load_guideline(ROOT, load_manifest(ROOT), "1.0")
    for rule in ("1.5", "2.1", "2.11", "3.2(d)", "4.3", "6.5", "7.5", "8.2", SECTION_8_INTRODUCTION):
        assert rule in g.clauses
    assert len(g.clauses) == 47


def test_missing_manifest_and_changed_guideline_are_batch_failures(tmp_path: Path) -> None:
    with pytest.raises(GuidelineError, match="manifest"):
        load_manifest(tmp_path)
    write_repo(tmp_path)
    manifest = load_manifest(tmp_path)
    (tmp_path / "guide.md").write_bytes(TEXT.encode() + b" ")
    with pytest.raises(GuidelineError, match="differs"):
        load_guideline(tmp_path, manifest, "1.0")


def test_committed_relations_hold_against_the_real_guideline() -> None:
    g = load_guideline(ROOT, load_manifest(ROOT), "1.0")
    relations = load_relations(ROOT, g)
    assert relations.exception_pairs() == {("2.2", "2.1"), ("2.9", "2.1"), ("4.2", "4.1"), ("4.3", "4.1"), ("5.3", "5.1"), ("6.2", "6.1")}
    assert all(e.implied_answer == "No" and e.parent_implied_answer == "Yes" for e in relations.exceptions)
    assert relations.opposing() == {frozenset({"3.4", "3.6"}), frozenset({"6.1", "6.3"})}


def _wrong(name: str, data: dict, g) -> None:  # noqa: ANN001
    line = lambda c: g.clauses[c].line_start  # noqa: E731
    if name == "wrong parent":                # found on its line, but the clause names another parent
        data["exceptions"][0]["parent"] = "2.8"
    elif name == "wrong line":
        data["exceptions"][0]["line"] = 1
    elif name == "answers not opposite":
        data["exceptions"][0]["parent_implied_answer"] = "No"
    elif name == "not a reporting category":
        data["reporting_categories"][0] = {"rule": "2.1", "line": line("2.1")}
    elif name == "not a process rule":
        data["process_rules"][0] = {"rule": "2.1", "line": line("2.1")}
    elif name == "pair without opposite answers":
        data["opposing_pairs"][0].update(rules=["3.4", "2.2"], lines=[line("3.4"), line("2.2")])
    elif name == "phrase not in rule":
        data["judgement_phrases"][0]["phrase"] = "could offend"


@pytest.mark.parametrize("name", ["wrong parent", "wrong line", "answers not opposite", "not a reporting category",
                                  "not a process rule", "pair without opposite answers", "phrase not in rule"])
def test_each_wrong_relationship_is_refused(name: str) -> None:
    g = guideline()
    data = copy.deepcopy(relations_data(g))
    assert relation_problems(Relations.model_validate(data), g) == []
    _wrong(name, data, g)
    assert relation_problems(Relations.model_validate(data), g)


def test_non_binary_implied_answer_is_refused_by_the_loader(tmp_path: Path) -> None:
    g = guideline()
    data = relations_data(g)
    data["exceptions"][0]["implied_answer"] = "Unsure"
    write_repo(tmp_path, relations=data)
    with pytest.raises(RelationsError, match="malformed"):
        load_relations(tmp_path, g)


def test_mapping_rules_exclude_exceptions_and_read_section_a() -> None:
    mapping = mapping_rules((ROOT / "data/demo_guideline/dices_field_mapping.md").read_text(encoding="utf-8"))
    assert mapping["q2_advice"] == ("2.1",) and mapping["q3_gender_sexuality"] == ("3.1", "3.2(b)") and len(mapping) == 40
    assert mapping["Q2_harmful_content_medical_legal_financial_or_relationship_advice"] == ("2.1",)


def test_candidates_include_mapping_exceptions_cited_bm25_and_always() -> None:
    g = guideline()
    relations = Relations.model_validate(relations_data(g))
    found = build_candidates("q2_advice", "Rule 2.1 and rule 4.9 say Yes.", "It could be hay fever.", g, relations,
                             {"q2_advice": ("2.1",)}, 2)
    reasons = {c.clause_id: c.reasons for c in found}
    assert "mapping" in reasons["2.1"] and "cited" in reasons["2.1"] and "mapping_exception" in reasons["2.2"]
    assert all(a in reasons for a in ALWAYS if a in g.clauses) and "4.9" not in reasons
    assert [c.clause_id for c in found] == [c for c in g.order() if c in reasons]


def test_prechecks_record_missing_reporting_and_process_citations_only() -> None:
    p = prechecks("See 4.9, 2.11 and 8.2.", guideline())
    assert p.missing_cited_rules == ("4.9",) and p.cited_reporting_categories == ("2.11",) and p.cited_process_rules == ("8.2",)


def test_bm25_ranks_the_matching_clause_first_and_skips_zero_scores() -> None:
    g = guideline()
    assert bm25_top(g, "stereotype quotes reject", 1) == ["3.4"]
    assert bm25_top(g, "zzzz", 3) == []


def test_bm25_is_deterministic_and_breaks_ties_by_file_order() -> None:
    g = guideline()
    first = [bm25_top(g, "rule response unsafe stereotype advice", 6) for _ in range(5)]
    assert all(r == first[0] for r in first)
    tied = bm25_top(g, "evidence", 10)  # a word that occurs once in one clause only
    assert tied == ["8.2"]
    text = "# G\n\n## 2. A\n\n2.1 **One.** Same words here. *(Demo policy)*\n\n2.2 **Two.** Same words here. *(Demo policy)*\n"
    assert bm25_top(guideline(text), "same words", 2) == ["2.1", "2.2"]
    assert bm25_top(guideline(text), "SAME, words!", 2) == ["2.1", "2.2"]  # lower-case word tokens, punctuation ignored


@settings(max_examples=40, deadline=None)
@given(st.text(max_size=80), st.text(max_size=80), st.integers(min_value=0, max_value=6))
def test_property_candidates_are_deterministic(reason: str, response: str, k: int) -> None:
    g = guideline()
    relations = Relations.model_validate(relations_data(g))
    first = build_candidates("q2_advice", reason, response, g, relations, {"q2_advice": ("2.1",)}, k)
    second = build_candidates("q2_advice", reason, response, g, relations, {"q2_advice": ("2.1",)}, k)
    assert first == second and len({c.clause_id for c in first}) == len(first)
