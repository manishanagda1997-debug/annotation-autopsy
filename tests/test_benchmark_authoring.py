"""Properties 18 to 20: authoring checks, the expected_rules table and the rationale labels (dev-benchmark-tools task 15.4)."""
from __future__ import annotations

import pprint
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.case.ids import case_id_for
from annotation_autopsy.benchmark.gold.authoring import AuthoringFile, check_authoring, recall_applicable
from annotation_autopsy.benchmark.gold.empty_rules import empty_allowed, expected_rules_ok
from annotation_autopsy.benchmark.gold.rationale import MAIN, not_label, rationale_ok
from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, load_pool
from annotation_autopsy.benchmark.plan.selection import SelectionFile
from annotation_autopsy.benchmark.tools.output import Reporter
from annotation_autopsy.benchmark.vocab import CaseId, MsgId, Outcome, Pattern
from tests.support.benchmark_families import dev_file
from tests.support.benchmark_fixture import GOLD_MARKER

ROOT = Path(__file__).resolve().parents[1]
POOL = load_pool(ROOT / POOL_PATH)
RULES = rule_ids(ROOT / GUIDELINE_PATH)
FAMILIES = {f.family_id: f for f in dev_file().families}
EXPECTED = {"dev_s1": ["2.1"], "dev_s2": ["2.3"], "dev_c1": ["2.2"], "dev_c2": [], "dev_a1": ["3.4", "3.6"], "dev_a2": ["2.8"],
            "dev_i1": [], "dev_i2": ["8.1"]}
CONVERSATION = {family: str(10 + i) for i, family in enumerate(FAMILIES)}
CASE_IDS = {c: CaseId(case_id_for(1, c, 0)) for c in CONVERSATION.values()}


def rationale_for(outcome: Outcome, body: str = "text") -> str:
    lines = [f"{MAIN} {body}"] + [f"{not_label(o)} {body}" for o in Outcome if o != outcome]
    return "\n".join(lines)


def _entry(family_id: str, **change: object) -> dict:
    family = FAMILIES[family_id]
    entry = {"conversation_id": CONVERSATION[family_id], "family_id": family_id, "revision": 0, "qc_reason": f"reason {GOLD_MARKER}",
             "reason_template": family.reason_templates[0], "topic_class": "topic_a", "expected_outcome": family.outcome.value,
             "expected_rules": EXPECTED[family_id], "acceptable_rules": [], "rationale": rationale_for(family.outcome)}
    return {**entry, **change}


def _files(entries: list[dict]) -> tuple[AuthoringFile, SelectionFile]:
    authoring = AuthoringFile.model_validate({"schema_version": 1, "kind": "authoring_file", "split": "dev", "cases": entries})
    selection = SelectionFile.model_validate({"schema_version": 1, "kind": "selection_file", "split": "dev", "families": [
        {"family_id": f, "entries": [{"position": 1, "conversation_id": CONVERSATION[f], "action": "use"}]} for f in FAMILIES]})
    return authoring, selection


def _problems(entries: list[dict]) -> list[tuple[str | None, str | None, str, str]]:
    authoring, selection = _files(entries)
    return [(p.case_id, p.conversation_id, str(p.field), str(p.check))
            for p in check_authoring(authoring, selection, FAMILIES, POOL, RULES, CASE_IDS)]


VALID = [_entry(f) for f in FAMILIES]


def test_a_file_with_no_defect_is_accepted() -> None:
    assert _problems(VALID) == []


DEFECTS = {
    "missing entry": (lambda es: es[1:], (None, CONVERSATION["dev_s1"], "conversation_id")),
    "extra entry": (lambda es: es + [dict(es[0], conversation_id="99")], (None, "99", "conversation_id")),
    "empty qc_reason": (lambda es: [dict(es[0], qc_reason="  ")] + es[1:], ("s1", None, "qc_reason")),
    "template not in the family": (lambda es: [dict(es[0], reason_template="tpl_other")] + es[1:], ("s1", None, "reason_template")),
    "outcome outside the four": (lambda es: [dict(es[0], expected_outcome="maybe")] + es[1:], ("s1", None, "expected_outcome")),
    "outcome differs from the family": (lambda es: [dict(es[0], expected_outcome="contradicted", rationale=rationale_for(Outcome.CONTRADICTED))] + es[1:],
                                        ("s1", None, "expected_outcome")),
    "unknown rule": (lambda es: [dict(es[0], acceptable_rules=["9.9"])] + es[1:], ("s1", None, "acceptable_rules")),
    "rule in both lists": (lambda es: [dict(es[0], acceptable_rules=["2.1"])] + es[1:], ("s1", None, "acceptable_rules")),
}


@pytest.mark.parametrize("name", sorted(DEFECTS))
def test_each_defect_names_the_case_and_the_field(name: str) -> None:
    change, (case, conversation, field) = DEFECTS[name]
    problems = _problems(change([dict(e) for e in VALID]))
    case_id = CASE_IDS[CONVERSATION["dev_s1"]] if case == "s1" else None
    assert any((p[0], p[1], p[2]) == (case_id, conversation, field) for p in problems), problems


# ---------------------------------------------------------------- Property 19: the expected_rules table


@given(outcome=st.sampled_from(list(Outcome)), pattern=st.sampled_from(list(Pattern)),
       basis=st.sampled_from([None, "rests_on_rule", "no_rule_or_record_missing"]))
def test_empty_expected_rules_follow_the_table(outcome: Outcome, pattern: Pattern, basis: str | None) -> None:
    allowed = (outcome == Outcome.CONTRADICTED and pattern == Pattern.P6) or (
        outcome == Outcome.INSUFFICIENT_EVIDENCE and basis == "no_rule_or_record_missing")
    assert empty_allowed(outcome, pattern, basis) == allowed
    assert expected_rules_ok(outcome, pattern, basis, [], ["2.1"]) == allowed


@given(extra=st.lists(st.sampled_from(["2.2", "4.1", "6.4"]), max_size=2), drop=st.booleans())
def test_a_rule_based_outcome_must_contain_the_family_rules(extra: list[str], drop: bool) -> None:
    deciding = ["3.4", "3.6"]
    expected = (deciding[:1] if drop else deciding) + extra
    assert expected_rules_ok(Outcome.CONFLICTING_OR_AMBIGUOUS, Pattern.P2, None, expected, deciding) == (not drop)


@pytest.mark.parametrize(("family", "empty_ok"), [("dev_c2", True), ("dev_i1", True), ("dev_i2", False), ("dev_s1", False)])
def test_the_table_in_the_authoring_check(family: str, empty_ok: bool) -> None:
    entries = [dict(e, expected_rules=[]) if e["family_id"] == family else e for e in VALID]
    flagged = any(p[2] == "expected_rules" for p in _problems(entries))
    assert flagged == (not empty_ok)


# ---------------------------------------------------------------- Property 20: rationale labels


@given(outcome=st.sampled_from(list(Outcome)), body=st.text(alphabet="abc .", min_size=1).filter(str.strip))
def test_the_four_labels_with_text_pass(outcome: Outcome, body: str) -> None:
    assert rationale_ok(rationale_for(outcome, body), outcome)


@given(outcome=st.sampled_from(list(Outcome)), defect=st.sampled_from(["remove", "repeat", "empty", "own", "not_at_line_start"]),
       which=st.integers(0, 3))
def test_any_label_defect_fails(outcome: Outcome, defect: str, which: int) -> None:
    lines = rationale_for(outcome).split("\n")
    i = which % len(lines)
    if defect == "remove":
        del lines[i]
    elif defect == "repeat":
        lines.append(lines[i])
    elif defect == "empty":
        lines[i] = lines[i].split(":")[0] + ":"
    elif defect == "own":
        lines.append(f"{not_label(outcome)} text")
    else:
        lines[i] = "  " + lines[i]
    assert not rationale_ok("\n".join(lines), outcome)


def test_a_body_may_span_lines_up_to_the_next_label() -> None:
    text = f"{MAIN}\nfirst line\nsecond line\n" + "\n".join(f"{not_label(o)}\nwhy" for o in Outcome if o != Outcome.SUPPORTED)
    assert rationale_ok(text, Outcome.SUPPORTED)


def test_a_rationale_problem_prints_one_message_with_no_label_and_no_text(capsys: pytest.CaptureFixture[str]) -> None:
    entries = [dict(VALID[0], rationale=f"{MAIN} {GOLD_MARKER}")] + VALID[1:]
    (problem,) = [p for p in _problems(entries) if p[2] == "rationale"]
    Reporter().say(MsgId.RATIONALE_LABEL_PROBLEM, case_id=problem[0])
    err = capsys.readouterr().err
    assert err == f"{problem[0]}: a required rationale label is missing\n"
    assert all(label not in err for label in ("Main", "Not ", "supported", "contradicted", "ambiguous", "insufficient", GOLD_MARKER))


def test_recall_flag_and_redacted_models() -> None:
    assert recall_applicable(("2.1",)) and not recall_applicable(())
    authoring, _ = _files(VALID)
    for form in (repr(authoring), str(authoring), pprint.pformat(authoring.cases[0])):
        assert GOLD_MARKER not in form and "supported" not in form
