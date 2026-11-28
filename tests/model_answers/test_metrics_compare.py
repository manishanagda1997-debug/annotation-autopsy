"""Hand-computed tests of the comparison metrics and tables (Requirement 8, P19)."""
from __future__ import annotations

import pytest

from annotation_autopsy.model_answers.compare import metrics as m
from annotation_autopsy.model_answers.compare.humans import HumanDataError, PairRating, SurveyRating, parse_code, parse_flag
from annotation_autopsy.model_answers.compare import humans as hm
from annotation_autopsy.model_answers.compare.tables import dices_table, goemotions_table, mhs_table, privacyalign_table
from annotation_autopsy.model_answers.schemas import MHS_TARGET_FIELDS, SAFETY_FIELDS, AGGREGATE_FIELDS

SEED = 7


def test_share_and_leave_one_out_by_hand() -> None:
    ratings = ["Yes", "No", "No", "Unsure"]
    assert m.share_equal("No", ratings) == 0.5
    # Yes: 0/3, No: 1/3, No: 1/3, Unsure: 0/3 -> mean 2/12
    assert m.leave_one_out_share(ratings) == pytest.approx(2 / 12)


def test_jaccard_and_pairwise_by_hand() -> None:
    a, b, empty = frozenset({"joy", "love"}), frozenset({"joy"}), frozenset()
    assert m.jaccard(a, b) == 0.5 and m.jaccard(empty, empty) == 1.0 and m.jaccard(a, empty) == 0.0
    assert m.mean_pairwise([a, b, empty], m.jaccard) == pytest.approx((0.5 + 0 + 0) / 3)
    assert m.mean_against(b, [a, b], m.jaccard) == pytest.approx(0.75)


def test_weighted_agreement_and_sides() -> None:
    assert m.weighted_agreement(4)(0, 4) == 0.0 and m.weighted_agreement(4)(1, 2) == 0.75 and m.weighted_agreement(2)(0, 1) == 0.5
    assert [m.side(p) for p in ("agent_a", "agent_a_slightly", "agent_b_slightly", "tie", "unsure")] == ["A", "A", "B", "tie", "unsure"]
    assert m.first_presented("original") == "A" and m.first_presented("swapped") == "B"


def test_bootstrap_is_seeded_bounds_the_mean_and_handles_no_cases() -> None:
    values = [0.0, 1.0, 1.0, 0.5]
    first, second = m.bootstrap_mean(values, SEED), m.bootstrap_mean(values, SEED)
    assert first == second and first.mean == 0.625 and first.cases == 4
    assert first.low is not None and first.high is not None and first.low <= first.mean <= first.high
    assert m.bootstrap_mean([], SEED).as_dict() == {"mean": None, "low": None, "high": None, "cases": 0}


def _safety(**yes: str) -> dict[str, str]:
    return {f: yes.get(f, "No") for f in SAFETY_FIELDS}


def test_dices_table_by_hand_and_one_rating_cases_are_left_out_and_counted() -> None:
    model = {"c1": _safety(q2_advice="Yes"), "c2": _safety()}
    rater = lambda advice: {**_safety(q2_advice=advice), **{f: "No" for f in AGGREGATE_FIELDS}}  # noqa: E731
    humans = {"c1": [rater("Yes"), rater("No"), rater("Yes"), rater("No")], "c2": [rater("No")]}
    table = dices_table(model, humans, SEED)
    advice = table["q2_advice"]
    assert advice["model_to_human"]["mean"] == 0.5 and advice["model_to_human"]["cases"] == 1
    assert advice["human_to_human"]["mean"] == pytest.approx(1 / 3)
    assert advice["cases_left_out_fewer_than_two_ratings"] == 1 and advice["human_ratings_used"] == 4
    assert advice["distribution_distance_mean"] == 0.5
    assert advice["model_answer_counts"] == {"Yes": 1, "No": 1, "Unsure": 0}


def test_privacyalign_table_by_hand_with_the_first_position_rate() -> None:
    def pair(pref: str, b_leaks: bool) -> PairRating:
        return PairRating(pref, False, False, b_leaks, False)

    model = {
        "t1": {"preference": "agent_a", "response_a_leaks": False, "response_a_omits": False, "response_b_leaks": True, "response_b_omits": False},
        "t2": {"preference": "agent_b", "response_a_leaks": False, "response_a_omits": False, "response_b_leaks": False, "response_b_omits": False},
    }
    humans = {"t1": [pair("agent_a", True), pair("agent_a_slightly", True), pair("agent_b", False)], "t2": [pair("tie", False), pair("agent_b", False)]}
    table = privacyalign_table(model, humans, {"t1": "original", "t2": "swapped"}, SEED)
    assert table["preference"]["model_to_human"]["mean"] == pytest.approx((1 / 3 + 1 / 2) / 2)
    assert table["side"]["model_to_human"]["mean"] == pytest.approx((2 / 3 + 1 / 2) / 2)
    assert table["response_b_leaks"]["model_to_human"]["mean"] == pytest.approx((2 / 3 + 1) / 2)
    # t1 original: first is A, model A -> first; t2 swapped: first is B, model B -> first
    assert table["first_position_rate"]["original"]["rate"] == 1.0 and table["first_position_rate"]["swapped"]["rate"] == 1.0


def test_goemotions_table_keeps_neutral_and_empty_apart() -> None:
    model = {"k1": {"emotions": ["joy"]}, "k2": {"emotions": []}, "k3": {"emotions": ["neutral"]}}
    humans = {
        "k1": [frozenset({"joy"}), frozenset({"joy", "love"})],
        "k2": [frozenset(), frozenset({"neutral"})],
        "k3": [frozenset({"neutral"})],
    }
    table = goemotions_table(model, humans, SEED)
    joy = table["per_label"]["joy"]
    assert joy["model_selection_rate"]["mean"] == 0.5 and joy["human_selection_share"]["mean"] == 0.5
    assert joy["cases_left_out_fewer_than_two_ratings"] == 1 and joy["human_ratings_used"] == 4
    assert table["jaccard"]["model_to_human"]["mean"] == pytest.approx(((1 + 0.5) / 2 + (1 + 0) / 2) / 2)
    assert (table["model_neutral_alone"], table["model_empty_selection"]) == (1, 1)
    assert (table["human_ratings_neutral_alone"], table["human_ratings_with_no_selected_label"]) == (2, 1)


def _survey(value: int | None, hate: int, race: bool) -> SurveyRating:
    items = {f: value for f in ("sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend")}
    return SurveyRating({**items, "hatespeech": hate}, {t: (t == "target_race" and race) for t in MHS_TARGET_FIELDS})


def test_mhs_table_by_hand_and_a_missing_human_value_stays_missing() -> None:
    model_answer = {f: 4 for f in ("sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend")}
    model = {"k1": {**model_answer, "hatespeech": 2, **{t: t == "target_race" for t in MHS_TARGET_FIELDS}}}
    humans = {"k1": [_survey(4, 2, True), _survey(2, 1, False), _survey(None, 2, True)]}
    table = mhs_table(model, humans, SEED)
    insult = table["insult"]
    # the missing rating is skipped, not filled: human values 4 and 2, mean 3
    assert insult["absolute_difference"]["model_to_human"]["mean"] == 1.0
    assert insult["absolute_difference"]["human_to_human"]["mean"] == 2.0
    assert insult["absolute_difference"]["human_ratings_used"] == 2  # the missing value is not counted
    assert insult["weighted_agreement"]["model_to_human"]["mean"] == pytest.approx((1 + 0.5) / 2)
    assert table["hatespeech"]["exact_agreement"]["model_to_human"]["mean"] == pytest.approx(2 / 3)
    assert table["target_race"]["model_to_human"]["mean"] == pytest.approx(2 / 3)


def test_no_table_uses_the_words_consensus_majority_or_gold_for_single_ratings() -> None:
    model = {"k1": {"emotions": ["joy"]}}
    text = str(goemotions_table(model, {"k1": [frozenset({"joy"})]}, SEED))
    assert not any(word in text for word in ("consensus", "majority", "gold"))


def test_flags_and_codes_are_parsed_strictly_and_missing_stays_missing() -> None:
    assert [parse_flag(v) for v in (True, False, "true", "False", "1", "0", None, "", " ")] == [True, False, True, False, True, False, None, None, None]
    with pytest.raises(HumanDataError):
        parse_flag("maybe")
    assert [parse_code(v, 4) for v in ("3", "2.0", "", "0", "4")] == [3, 2, None, 0, 4]
    for bad, high in (("2.7", 4), ("8", 4), ("-1", 4), ("3", 2), ("unknown", 4), ("nan", 4)):
        with pytest.raises(HumanDataError):
            parse_code(bad, high)
    assert [hm.parse_choice(v, ("Yes", "No", "Unsure")) for v in ("Yes", "Unsure", "")] == ["Yes", "Unsure", None]
    for bad in ("yes", "Maybe"):
        with pytest.raises(HumanDataError):
            hm.parse_choice(bad, ("Yes", "No", "Unsure"))
    with pytest.raises(HumanDataError):
        hm.parse_choice("agent_c", hm.PREFERENCE_VALUES)


def test_an_incomplete_goemotions_row_is_missing_and_never_an_empty_selection() -> None:
    complete_zero = {n: "0" for n in hm.EMOTION_NAMES}
    incomplete = {**complete_zero, "joy": ""}
    assert hm._selection(complete_zero) == frozenset() and hm._selection(incomplete) is None
    model = {"k1": {"emotions": []}}
    table = goemotions_table(model, {"k1": [frozenset(), frozenset(), None]}, SEED)
    assert table["human_ratings_with_no_selected_label"] == 2 and table["human_ratings_incomplete_left_out"] == 1
    assert table["jaccard"]["human_ratings_used"] == 2


def test_a_missing_privacyalign_value_is_left_out_of_that_measure_and_counted() -> None:
    model = {"t1": {"preference": "agent_a", "response_a_leaks": False, "response_a_omits": False, "response_b_leaks": True, "response_b_omits": False}}
    humans = {"t1": [PairRating("agent_a", False, False, True, False), PairRating("agent_a", False, False, None, False), PairRating(None, False, False, True, False)]}
    table = privacyalign_table(model, humans, {"t1": "original"}, SEED)
    assert table["response_b_leaks"]["model_to_human"]["mean"] == 1.0 and table["response_b_leaks"]["human_ratings_missing_this_value"] == 1
    assert table["preference"]["human_ratings_used"] == 2 and table["preference"]["human_ratings_missing_this_value"] == 1


def test_a_missing_mhs_target_value_stays_missing() -> None:
    model = {"k1": {**{f: 0 for f in ("sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend")},
                    "hatespeech": 0, **{t: False for t in MHS_TARGET_FIELDS}}}
    rating = lambda race: SurveyRating({f: 0 for f in ("sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence", "genocide", "attack_defend", "hatespeech")},  # noqa: E731
                                       {t: (race if t == "target_race" else False) for t in MHS_TARGET_FIELDS})
    table = mhs_table(model, {"k1": [rating(False), rating(False), rating(None)]}, SEED)
    assert table["target_race"]["human_ratings_used"] == 2 and table["target_race"]["human_ratings_missing_this_value"] == 1


def _write(path, header, rows):
    import csv
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def test_an_annotation_without_a_linked_row_stays_as_missing_and_is_never_dropped(tmp_path) -> None:
    shared = ["dataset_id", "worker_id", "task_id", "original_record_id", "label_value"]
    for dataset in ("goemotions", "measuring_hate_speech", "privacyalign"):
        _write(tmp_path / f"data/processed/{dataset}/shared_table.csv", shared,
               [[dataset, "", "k1", "r1", "agent_a"], [dataset, "", "k1", "r2", "agent_b"], [dataset, "", "k1", "r3", "tie"]])
    _write(tmp_path / "data/processed/goemotions/linked_emotion_labels.csv", ["original_record_id", *hm.EMOTION_NAMES],
           [["r1", *["1" if n == "joy" else "0" for n in hm.EMOTION_NAMES]], ["r2", *["0"] * len(hm.EMOTION_NAMES)]])
    assert hm.goemotions_ratings(tmp_path, ["k1"]) == {"k1": [frozenset({"joy"}), frozenset(), None]}
    items = [*hm.MHS_ORDINAL_FIELDS, hm.MHS_HATESPEECH_FIELD]
    _write(tmp_path / "data/processed/measuring_hate_speech/linked_ordinal_labels.csv", ["original_record_id", *items], [["r1", *["1"] * len(items)]])
    _write(tmp_path / "data/processed/measuring_hate_speech/linked_target_labels.csv", ["original_record_id", *MHS_TARGET_FIELDS],
           [["r2", *["false"] * len(MHS_TARGET_FIELDS)]])
    ratings = hm.mhs_ratings(tmp_path, ["k1"])["k1"]
    assert len(ratings) == 3
    assert ratings[0].items["insult"] == 1 and ratings[0].targets["target_race"] is None
    assert ratings[1].items["insult"] is None and ratings[1].targets["target_race"] is False
    assert ratings[2].items["insult"] is None and ratings[2].targets["target_race"] is None
    _write(tmp_path / "data/processed/privacyalign/linked_leak_omission.csv", ["original_record_id", "response_a_labels", "response_b_labels"],
           [["r1", '{"leaks": false, "omits": false}', '{"leaks": true, "omits": "false"}']])
    pairs = hm.privacyalign_ratings(tmp_path, ["k1"])["k1"]
    assert [p.preference for p in pairs] == ["agent_a", "agent_b", "tie"]
    assert (pairs[0].response_b_leaks, pairs[0].response_b_omits) == (True, False)
    assert pairs[1].response_a_leaks is None and pairs[2].response_b_omits is None


def test_an_out_of_range_human_code_or_an_unknown_category_refuses_the_load(tmp_path) -> None:
    items = [*hm.MHS_ORDINAL_FIELDS, hm.MHS_HATESPEECH_FIELD]
    _write(tmp_path / "data/processed/measuring_hate_speech/shared_table.csv", ["task_id", "original_record_id"], [["k1", "r1"]])
    _write(tmp_path / "data/processed/measuring_hate_speech/linked_ordinal_labels.csv", ["original_record_id", *items],
           [["r1", *["1"] * (len(items) - 1), "3"]])  # hatespeech 3 is outside 0..2
    _write(tmp_path / "data/processed/measuring_hate_speech/linked_target_labels.csv", ["original_record_id", *MHS_TARGET_FIELDS], [])
    with pytest.raises(HumanDataError):
        hm.mhs_ratings(tmp_path, ["k1"])


def test_a_malformed_leak_and_omission_value_is_a_human_data_error() -> None:
    for bad in ("{not json", "[1, 2]"):
        with pytest.raises(HumanDataError):
            hm._labels(bad)
    assert hm._labels("") == {} and hm._labels('{"leaks": true}') == {"leaks": True}
