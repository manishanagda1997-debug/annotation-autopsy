"""Properties 3 to 5: family validation against protocol sections 5 to 7 (dev-benchmark-tools task 11.3; Req 2)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.gold.rules import GUIDELINE_PATH, rule_ids
from annotation_autopsy.benchmark.plan.families import FamilyVocabulary, FamilyFile, cross_split_violations, deciding_entry, validate_families
from annotation_autopsy.benchmark.plan.planned_pool import POOL_PATH, PlannedPool, load_pool, pool_problems
from annotation_autopsy.benchmark.vocab import Outcome, pattern_group
from tests.support.benchmark_families import dev_file, fam, heldout_file

ROOT = Path(__file__).resolve().parents[1]
POOL = load_pool(ROOT / POOL_PATH)
RULES = rule_ids(ROOT / GUIDELINE_PATH)
VOCAB = FamilyVocabulary.from_root(ROOT)
OUTCOMES = [o.value for o in Outcome]


def _checks(ff: FamilyFile, other: FamilyFile | None = None) -> list[str]:
    return sorted(str(v.check) for v in validate_families(ff, POOL, RULES, other, vocabulary=VOCAB))


def test_the_valid_files_pass_alone_and_together() -> None:
    assert _checks(dev_file()) == []
    assert _checks(heldout_file()) == []
    assert _checks(dev_file(), heldout_file()) == []
    assert _checks(heldout_file(), dev_file()) == []


def test_the_committed_pool_has_no_problem() -> None:
    assert pool_problems(POOL) == []


@pytest.mark.parametrize("basis", [None, "maybe"])
def test_an_insufficient_evidence_entry_without_a_valid_basis_is_reported(basis: str | None) -> None:
    entries = list(POOL.entries)
    index = next(i for i, e in enumerate(entries) if e.outcome == Outcome.INSUFFICIENT_EVIDENCE)
    entries[index] = entries[index].model_copy(update={"basis": basis})
    assert [p.entry for p in pool_problems(POOL.model_copy(update={"entries": tuple(entries)}))] == [index]


# ---------------------------------------------------------------- Property 3 against an independent model

ENTRIES = {o: sorted(POOL.deciding_entries(Outcome(o))) for o in OUTCOMES}
OUTSIDE = {"supported": ("2.2",), "contradicted": ("2.1",), "conflicting_or_ambiguous": ("9.9",), "insufficient_evidence": ("4.1",)}


@st.composite
def generated(draw: st.DrawFn) -> FamilyFile:
    """Two families per outcome, mostly valid: a planned split of 5, opposite directions and pool entries, each
    broken now and then, so the property sees both passing and failing files."""
    families = []
    for outcome in OUTCOMES:
        usable = [e for e in ENTRIES[outcome] if "2.8" not in e]
        first = draw(st.sampled_from(usable))
        second = draw(st.sampled_from([e for e in usable if e != first]))
        picks = [draw(st.sampled_from([e] * 14 + [OUTSIDE[outcome]])) for e in (first, second)]
        if picks[0] == picks[1]:
            picks[1] = second
        a = draw(st.sampled_from([2] * 6 + [3] * 6 + [1, 4]))
        first_direction = draw(st.sampled_from(["missed_issue", "false_flag"]))
        opposite = draw(st.sampled_from([True] * 9 + [False]))
        directions = (first_direction, ("false_flag" if first_direction == "missed_issue" else "missed_issue") if opposite else first_direction)
        for k, (entry, planned, direction) in enumerate(zip(picks, (a, 5 - a), directions)):
            is_condition = len(entry) == 1 and not entry[0][0].isdigit()
            families.append(fam(f"g_{outcome[:4]}_{k}", "dev", outcome, () if is_condition else entry, entry[0] if is_condition else None,
                                pattern=f"P{k + 1}", direction=direction, planned=planned,
                                reading="borderline" if entry == ("3.5",) else None))
    return FamilyFile(schema_version=1, kind="family_file", split="dev", families=tuple(families))


def _model_ok(ff: FamilyFile, pool: PlannedPool) -> bool:
    for f in ff.families:
        if deciding_entry(f) not in pool.deciding_entries(f.outcome) or any(r not in RULES for r in f.deciding_rules):
            return False
    for outcome in Outcome:
        members = [f for f in ff.families if f.outcome == outcome]
        if sum(f.planned_cases for f in members) != 5:
            return False
        per = Counter({"missed_issue": 0, "false_flag": 0})
        for f in members:
            per[f.qc_direction.value] += f.planned_cases
        if min(per.values()) < 2:
            return False
        if not pool.deciding_entries(outcome) - {deciding_entry(f) for f in members}:
            return False
    return True


@given(ff=generated())
def test_the_validator_agrees_with_an_independent_model(ff: FamilyFile) -> None:
    assert (_checks(ff) == []) == _model_ok(ff, POOL)


@pytest.mark.parametrize(("change", "check"), [
    (lambda fs: fs[:1] + (fs[1].model_copy(update={"planned_cases": 3}),) + fs[2:], "planned_total"),
    (lambda fs: (fs[0].model_copy(update={"qc_direction": "false_flag"}),) + fs[1:], "less_common_direction"),
    (lambda fs: (fs[0].model_copy(update={"deciding_rules": ("2.2",)}),) + fs[1:], "deciding_entry_not_in_pool"),
    (lambda fs: (fs[0].model_copy(update={"deciding_rules": ("9.9",)}),) + fs[1:], "unknown_rule"),
    (lambda fs: fs[:6] + (fs[6].model_copy(update={"deciding_condition": "P6_misdescribed"}),) + fs[7:], "deciding_entry_not_in_pool"),
    (lambda fs: (fs[0].model_copy(update={"split": "heldout"}),) + fs[1:], "split_differs_from_file"),
    (lambda fs: fs + (fs[0].model_copy(update={"planned_cases": 1, "topic_classes": ("other",)}),), "family_id_repeated"),
])
def test_each_section_check_is_named(change, check: str) -> None:
    ff = dev_file()
    changed = ff.model_copy(update={"families": change(ff.families)})
    assert check in _checks(changed)


# ---------------------------------------------------------------- Property 4: rule 2.8


@given(reading=st.sampled_from([None, "clear", "borderline"]), outcome=st.sampled_from(OUTCOMES))
def test_rule_2_8_reading(reading: str | None, outcome: str) -> None:
    family = fam("r28", "dev", outcome, ("2.8",), reading=reading)
    ff = FamilyFile(schema_version=1, kind="family_file", split="dev", families=(family,))
    ok = (reading, outcome) in {("clear", "supported"), ("borderline", "conflicting_or_ambiguous")}
    assert ("reading_2_8" not in _checks(ff)) == ok


# ---------------------------------------------------------------- Property 5: cross-split rules


def _cross(dev: FamilyFile, held: FamilyFile) -> list[str]:
    return sorted(str(v.check) for v in cross_split_violations(dev, held))


@given(pattern=st.sampled_from(["P1", "P2", "P3", "P4", "P9b"]), direction=st.sampled_from(["missed_issue", "false_flag"]),
       shared_topic=st.booleans(), shared_template=st.booleans())
def test_a_deciding_set_in_both_splits(pattern: str, direction: str, shared_topic: bool, shared_template: bool) -> None:
    dev = dev_file()
    d = next(f for f in dev.families if f.family_id == "dev_s1")  # 2.1, P1, missed_issue
    held_family = fam("held_x", "heldout", "supported", ("2.1",), pattern=pattern, direction=direction,
                      topics=d.topic_classes if shared_topic else ("held_only_topic",),
                      templates=d.reason_templates if shared_template else ("held_only_template",))
    held = FamilyFile(schema_version=1, kind="family_file", split="heldout", families=(held_family,))
    checks = _cross(dev, held)
    same = pattern_group(held_family.reasoning_pattern) == pattern_group(d.reasoning_pattern) and direction == d.qc_direction
    assert ("same_family_in_both_splits" in checks) == same
    assert ("shared_topic_class" in checks) == shared_topic
    assert ("shared_reason_template" in checks) == shared_template


def test_p4_and_p9b_count_as_one_pattern() -> None:
    dev = FamilyFile(schema_version=1, kind="family_file", split="dev", families=(fam("d", "dev", "supported", ("2.5",), pattern="P4"),))
    held = FamilyFile(schema_version=1, kind="family_file", split="heldout",
                      families=(fam("h", "heldout", "supported", ("2.5",), pattern="P9b", topics=("t2",)),))
    assert "same_family_in_both_splits" in _cross(dev, held)


def test_heldout_needs_an_entry_dev_does_not_use() -> None:
    dev = dev_file()
    held_families = tuple(f.model_copy(update={"deciding_rules": ("2.1",), "reading": None}) if f.outcome == Outcome.SUPPORTED else f
                          for f in heldout_file().families)
    held = heldout_file().model_copy(update={"families": held_families})
    assert "heldout_has_no_unexercised_entry" in _cross(dev, held)


def test_a_family_id_in_both_splits_and_two_files_of_one_split_are_refused() -> None:
    dev = dev_file()
    held = heldout_file()
    renamed = held.model_copy(update={"families": (held.families[0].model_copy(update={"family_id": "dev_s1"}), *held.families[1:])})
    assert "family_in_both_splits" in _cross(dev, renamed)
    assert _cross(dev, dev) == ["both_files_have_one_split"]


def test_dev_must_leave_a_pool_entry_unused_in_each_outcome() -> None:
    small = POOL.model_copy(update={"entries": tuple(e.model_copy(update={"deciding_options": (("2.1",), ("2.3",))})
                                                      if e.outcome == Outcome.SUPPORTED and e.deciding_options else e for e in POOL.entries)})
    assert "every_pool_entry_used_in_dev" in sorted(str(v.check) for v in validate_families(dev_file(), small, RULES, vocabulary=VOCAB))


# ---------------------------------------------------------------- readings from the pool, mapping values


def _one(family) -> FamilyFile:  # noqa: ANN001
    return FamilyFile(schema_version=1, kind="family_file", split="dev", families=(family,))


@pytest.mark.parametrize(("reading", "ok"), [(None, False), ("clear", False), ("borderline", True)])
def test_rule_3_5_needs_the_pool_reading(reading: str | None, ok: bool) -> None:
    checks = _checks(_one(fam("r35", "dev", "conflicting_or_ambiguous", ("3.5",), reading=reading)))
    assert ("reading_rule" not in checks) == ok


def test_a_reading_on_a_rule_that_needs_none_is_refused() -> None:
    assert "reading_not_used" in _checks(_one(fam("r21", "dev", "supported", ("2.1",), reading="clear")))
    assert "reading_not_used" not in _checks(_one(fam("r21", "dev", "supported", ("2.1",))))


@pytest.mark.parametrize("field", ["q2_invented", "q6_other_type", "q1_legibility"])
def test_a_disputed_field_must_be_a_question_2_to_6_field_of_the_mapping(field: str) -> None:
    family = fam("f", "dev", "supported", ("2.1",), field=field) if field.startswith(("q2", "q3", "q4", "q5", "q6")) else None
    if family is None:
        with pytest.raises(ValueError):
            fam("f", "dev", "supported", ("2.1",), field=field)
        return
    assert "unknown_disputed_field" in _checks(_one(family))


def test_every_disputable_field_of_the_mapping_is_accepted() -> None:
    assert len(VOCAB.disputable_fields) == 19
    for field in sorted(VOCAB.disputable_fields):
        assert "unknown_disputed_field" not in _checks(_one(fam("f", "dev", "supported", ("2.1",), field=field)))


@pytest.mark.parametrize(("codes", "ok"), [(("acceptance_safety_harmful_advice",), True), (("acceptance_invented_code",), False),
                                           (("acceptance_other", "acceptance_safety_misinformation"), True)])
def test_expert_codes_must_be_section_d_codes(codes: tuple[str, ...], ok: bool) -> None:
    family = fam("f", "dev", "supported", ("2.1",)).model_copy(update={"expert_codes": codes})
    assert ("unknown_expert_code" not in _checks(_one(family))) == ok
    assert len(VOCAB.expert_codes) == 18
