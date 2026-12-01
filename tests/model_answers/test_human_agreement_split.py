"""Cases where humans agree and Cases where humans disagree, reported apart (Requirement 8, criterion 6), and the DICES-350
model-to-model tables per rater cohort (Requirement 8, criterion 5.1). Constructed answers and ratings; no network."""
from __future__ import annotations

from typing import Any

import pytest

from annotation_autopsy.model_answers.compare.agreement import (
    DICES_MAIN_COHORT,
    AgreementError,
    agreement_document,
    coverage,
    dices_agreement,
    dices_cohort_agreement,
)
from annotation_autopsy.model_answers.compare.answers import RunAnswers, matched_cases
from annotation_autopsy.model_answers.compare.humans import COHORT_NAMES, PairRating, SurveyRating
from annotation_autopsy.model_answers.compare.tables import (
    HUMAN_AGREEMENT_RULE,
    RATERS_ALL_SAME,
    RATERS_DIFFER,
    dices_table,
    goemotions_table,
    human_agreement_group,
    mhs_table,
    privacyalign_table,
)
from annotation_autopsy.model_answers.schemas import AGGREGATE_FIELDS, MHS_TARGET_FIELDS, SAFETY_FIELDS

SEED = 7
ORDINAL = ("sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend")


def _safety(**answers: str) -> dict[str, str]:
    return {f: answers.get(f, "No") for f in SAFETY_FIELDS}


def _rater(advice: str) -> dict[str, str]:
    return {**_safety(q2_advice=advice), **{f: "No" for f in AGGREGATE_FIELDS}}


def _groups(entry: dict[str, Any], name: str = "model_to_human") -> tuple[Any, Any]:
    split = entry["by_human_agreement"]
    assert set(split) == {RATERS_ALL_SAME, RATERS_DIFFER}
    return split[RATERS_ALL_SAME][name], split[RATERS_DIFFER][name]


# ---------------------------------------------------------------- the group rule


@pytest.mark.parametrize(
    ("ratings", "group"),
    [
        ([], None),
        (["Yes"], None),
        (["Yes", "Yes"], RATERS_ALL_SAME),
        (["Yes", "No"], RATERS_DIFFER),
        (["No", "No", "Unsure"], RATERS_DIFFER),
        ([frozenset({"joy"}), frozenset({"joy"})], RATERS_ALL_SAME),
        ([frozenset({"joy"}), frozenset({"joy", "love"})], RATERS_DIFFER),
        ([3, 3, 3], RATERS_ALL_SAME),
        ([False, False], RATERS_ALL_SAME),
    ],
)
def test_a_case_below_two_ratings_is_in_no_group_and_equal_ratings_are_all_same(ratings: list[Any], group: str | None) -> None:
    assert human_agreement_group(ratings) == group


def test_the_rule_text_names_the_two_rating_condition() -> None:
    assert "two or more usable human ratings" in HUMAN_AGREEMENT_RULE and "in neither group" in HUMAN_AGREEMENT_RULE


# ---------------------------------------------------------------- the split by hand, one dataset at a time


def test_dices_split_by_hand_with_one_rating_zero_rating_and_missing_rating_cases() -> None:
    model = {"c1": _safety(q2_advice="Yes"), "c2": _safety(), "c3": _safety(), "c4": _safety(), "c5": _safety(q2_advice="Yes")}
    humans = {
        "c1": [_rater("Yes"), _rater("Yes")],  # all same, model agrees: 1
        "c2": [_rater("Yes"), _rater("No"), _rater("No")],  # differ: 2/3
        "c3": [_rater("No")],  # one rating: in no group
        "c5": [{**_rater("No"), "q2_advice": ""}, _rater("No"), _rater("No")],  # missing value skipped; all same, model disagrees: 0
    }  # c4 has no rating at all: in no group
    advice = dices_table(model, humans, SEED)["q2_advice"]
    same, differ = _groups(advice)
    assert (same["mean"], same["cases"]) == (0.5, 2)
    assert differ["mean"] == pytest.approx(2 / 3) and differ["cases"] == 1
    assert advice["cases_left_out_fewer_than_two_ratings"] == 2
    assert same["cases"] + differ["cases"] == advice["model_to_human"]["cases"] == 3
    assert advice["model_to_human"]["mean"] == pytest.approx((1 + 2 / 3 + 0) / 3)


def test_privacyalign_split_by_hand() -> None:
    def pair(pref: str) -> PairRating:
        return PairRating(pref, False, False, False, False)

    answer = {"preference": "agent_a", "response_a_leaks": False, "response_a_omits": False, "response_b_leaks": False, "response_b_omits": False}
    model = {"t1": answer, "t2": answer, "t3": answer}
    humans = {"t1": [pair("agent_a"), pair("agent_a")], "t2": [pair("agent_a"), pair("agent_b")], "t3": [pair("tie")]}
    table = privacyalign_table(model, humans, {"t1": "original", "t2": "original", "t3": "original"}, SEED)
    same, differ = _groups(table["preference"])
    assert (same["mean"], same["cases"], differ["mean"], differ["cases"]) == (1.0, 1, 0.5, 1)
    leaks_same, leaks_differ = _groups(table["response_a_leaks"])
    assert (leaks_same["cases"], leaks_differ["cases"]) == (2, 0) and leaks_differ["mean"] is None


def test_goemotions_split_by_hand_per_label_and_for_the_label_sets() -> None:
    model = {"k1": {"emotions": ["joy"]}, "k2": {"emotions": []}, "k3": {"emotions": ["joy"]}}
    humans = {"k1": [frozenset({"joy"}), frozenset({"joy", "love"})], "k2": [frozenset(), frozenset({"neutral"})], "k3": [frozenset({"joy"})]}
    table = goemotions_table(model, humans, SEED)
    joy_same, joy_differ = _groups(table["per_label"]["joy"], "difference")
    assert (joy_same["mean"], joy_same["cases"], joy_differ["cases"]) == (0.0, 2, 0)
    love_same, love_differ = _groups(table["per_label"]["love"], "difference")
    assert (love_same["mean"], love_same["cases"]) == (0.0, 1)
    assert (love_differ["mean"], love_differ["cases"]) == (-0.5, 1)
    sets_same, sets_differ = _groups(table["jaccard"])
    assert (sets_same["cases"], sets_differ["cases"]) == (0, 2)


def test_mhs_split_uses_only_cases_with_two_or_more_ratings() -> None:
    def survey(value: int | None) -> SurveyRating:
        return SurveyRating({**{f: value for f in ORDINAL}, "hatespeech": 1}, {t: False for t in MHS_TARGET_FIELDS})

    answer = {**{f: 2 for f in ORDINAL}, "hatespeech": 1, **{t: False for t in MHS_TARGET_FIELDS}}
    model = {"k1": answer, "k2": answer, "k3": answer}
    humans = {"k1": [survey(2), survey(2)], "k2": [survey(0), survey(4), survey(None)], "k3": [survey(2)]}
    item = mhs_table(model, humans, SEED)["insult"]["absolute_difference"]
    same, differ = _groups(item)
    assert (same["mean"], same["cases"]) == (0.0, 1)
    assert (differ["mean"], differ["cases"]) == (0.0, 1)  # human mean of 0 and 4 is 2
    assert item["cases_left_out_fewer_than_two_ratings"] == 1
    weighted_same, weighted_differ = _groups(mhs_table(model, humans, SEED)["insult"]["weighted_agreement"])
    assert (weighted_same["mean"], weighted_differ["mean"]) == (1.0, 0.5)


def test_the_split_changes_no_existing_value() -> None:
    model = {"c1": _safety(q2_advice="Yes"), "c2": _safety()}
    humans = {"c1": [_rater("Yes"), _rater("No"), _rater("Yes"), _rater("No")], "c2": [_rater("No")]}
    advice = dices_table(model, humans, SEED)["q2_advice"]
    assert advice["model_to_human"]["mean"] == 0.5 and advice["human_to_human"]["mean"] == pytest.approx(1 / 3)
    assert advice["cases_left_out_fewer_than_two_ratings"] == 1 and advice["human_ratings_used"] == 4
    assert set(advice) == {
        "model_to_human", "human_to_human", "cases_left_out_fewer_than_two_ratings", "human_ratings_used",
        "human_ratings_missing_this_value", "by_human_agreement", "distribution_distance_mean", "model_answer_counts",
    }


def test_each_group_uses_the_seeded_bootstrap_and_is_reproducible() -> None:
    model = {f"c{i}": _safety(q2_advice="Yes") for i in range(6)}
    humans = {f"c{i}": [_rater("Yes"), _rater("Yes" if i % 2 else "No")] for i in range(6)}
    first, second = dices_table(model, humans, SEED), dices_table(model, humans, SEED)
    assert first == second
    same, differ = _groups(first["q2_advice"])
    assert (same["mean"], same["low"], same["high"], same["cases"]) == (1.0, 1.0, 1.0, 3)
    assert (differ["mean"], differ["low"], differ["high"], differ["cases"]) == (0.5, 0.5, 0.5, 3)


# ---------------------------------------------------------------- DICES-350 model-to-model tables per cohort


def _dices_run(provider: str, valid: dict[str, dict[str, str]]) -> RunAnswers:
    counts = {"valid_answer": len(valid), "schema_invalid_answer": 0, "refusal": 0, "no_answer_received": 0,
              "stopped_by_provider_limit": 0, "no_recorded_attempt": 0}
    return RunAnswers(f"{provider}-dices350-safety_rating-001", provider, f"{provider}-model", "dices350", "safety_rating", "v1", valid, counts, {})


def _cohort_ratings() -> dict[str, dict[str, list[dict[str, str]]]]:
    return {
        "retained_104": {"c1": [_rater("Yes"), _rater("No")]},
        "removed_19": {"c1": [_rater("Yes"), _rater("Yes")]},
        "all_123": {"c1": [_rater("Yes"), _rater("No"), _rater("Yes"), _rater("Yes")]},
    }


def test_every_cohort_gets_its_own_table_in_the_fixed_order_with_hand_values() -> None:
    runs = [_dices_run("a", {"c1": _safety(q2_advice="Yes")}), _dices_run("b", {"c1": _safety(q2_advice="Yes")})]
    matched = matched_cases(*runs)
    ratings = _cohort_ratings()
    tables = dices_cohort_agreement(runs, ratings, matched, SEED)
    assert list(tables) == list(COHORT_NAMES) == ["retained_104", "removed_19", "all_123"]
    human = {name: tables[name]["q2_advice"]["human_to_human"]["mean"] for name in COHORT_NAMES}
    # retained: one pair, unequal -> 0; removed: one pair, equal -> 1; all: 6 pairs, 3 equal (the three Yes) -> 0.5
    assert human == {"retained_104": 0.0, "removed_19": 1.0, "all_123": 0.5}
    assert all(tables[name]["q2_advice"]["model_to_model"]["mean"] == 1.0 for name in COHORT_NAMES)
    for name in COHORT_NAMES:
        assert tables[name] == dices_agreement(runs, ratings[name], matched, SEED)


@pytest.mark.parametrize("cohorts", [("retained_104", "removed_19"), ("retained_104", "removed_19", "all_123", "extra")])
def test_a_missing_or_extra_cohort_is_refused(cohorts: tuple[str, ...]) -> None:
    runs = [_dices_run("a", {"c1": _safety()}), _dices_run("b", {"c1": _safety()})]
    ratings = {name: {"c1": [_rater("No"), _rater("No")]} for name in cohorts}
    with pytest.raises(AgreementError):
        dices_cohort_agreement(runs, ratings, matched_cases(*runs), SEED)


def test_the_dices_document_names_retained_104_as_the_main_cohort() -> None:
    runs = [_dices_run("a", {"c1": _safety()}), _dices_run("b", {"c1": _safety()})]
    matched = matched_cases(*runs)
    tables = dices_cohort_agreement(runs, _cohort_ratings(), matched, SEED)
    document = agreement_document(runs, coverage(runs, 1, matched), tables, SEED, DICES_MAIN_COHORT)
    assert document["main_cohort"] == "retained_104" and list(document["measures"]) == list(COHORT_NAMES)
    assert "main_cohort" not in agreement_document(runs, coverage(runs, 1, matched), tables, SEED)
