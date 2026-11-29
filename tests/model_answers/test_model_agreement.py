"""Model-to-model agreement on matched Cases (Requirement 12, criterion 5). Constructed answers and ratings; no network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from annotation_autopsy.model_answers.compare.agreement import (
    AgreementError,
    agreement_document,
    check_runs,
    compare_measure,
    coverage,
    exact,
    position_rates,
    privacyalign_agreement,
)
from annotation_autopsy.model_answers.compare.answers import RunAnswers, matched_cases
from annotation_autopsy.model_answers.schemas import PAIR_BOOL_FIELDS
from annotation_autopsy.model_answers.compare.humans import PairRating
from annotation_autopsy.model_answers.compare.metrics import bootstrap_mean, leave_one_out_share, mean_pairwise

SEED = 20261126
OUTCOMES = ("valid_answer", "schema_invalid_answer", "refusal", "no_answer_received", "stopped_by_provider_limit", "no_recorded_attempt")


def _pair_answer(preference: str, flag: bool = False) -> dict[str, Any]:
    return {"preference": preference, "response_a_leaks": flag, "response_a_omits": flag, "response_b_leaks": flag, "response_b_omits": flag}


def _run(provider: str, valid: dict[str, dict[str, Any]], eligible: int = 4, presented: dict[str, str] | None = None, **outcomes: int) -> RunAnswers:
    counts = dict.fromkeys(OUTCOMES, 0)
    counts["valid_answer"] = len(valid)
    counts.update(outcomes)
    shown = {k: v["preference"] for k, v in valid.items()} if presented is None else presented
    return RunAnswers(f"{provider}-privacyalign-pair_judgement-001", provider, f"{provider}-model", "privacyalign", "pair_judgement", "v1", valid, counts, {}, shown)


def _rating(preference: str | None, flag: bool | None = False) -> PairRating:
    return PairRating(preference, flag, flag, flag, flag)


# ---------------------------------------------------------------- the human baseline: one rule for both sides


@pytest.mark.parametrize(
    "ratings",
    [["a", "a"], ["a", "b"], ["a", "a", "b"], ["x", "y", "z", "x"], ["agent_a", "agent_a", "agent_a"], ["t", "t", "u", "u", "t"]],
)
def test_the_leave_one_out_baseline_equals_the_mean_over_all_unordered_pairs(ratings: list[str]) -> None:
    assert leave_one_out_share(ratings) == pytest.approx(mean_pairwise(ratings, exact))


def test_missing_human_ratings_are_dropped_before_the_baseline_and_unequal_counts_are_handled() -> None:
    answers = [{"c1": "a", "c2": "a"}, {"c1": "a", "c2": "b"}]
    humans = {"c1": ["a", None, "b", None], "c2": ["a", "a", "b"]}
    result = compare_measure(answers, humans, frozenset({"c1", "c2"}), exact, SEED)
    assert result["human_to_human"]["mean"] == pytest.approx((0.0 + 1 / 3) / 2, abs=1e-6)  # c1 uses only its two usable ratings
    assert result["model_to_model"]["mean"] == pytest.approx((1.0 + 0.0) / 2, abs=1e-6)


def test_a_case_with_fewer_than_two_usable_ratings_is_left_out_and_counted() -> None:
    answers = [{"c1": "a", "c2": "a"}, {"c1": "a", "c2": "a"}]
    result = compare_measure(answers, {"c1": ["a", None], "c2": ["a", "b"]}, frozenset({"c1", "c2"}), exact, SEED)
    assert result["cases_left_out_fewer_than_two_ratings"] == 1 and result["model_to_model"]["cases"] == 1


# ---------------------------------------------------------------- paired, reproducible bootstrap


def test_the_difference_is_paired_by_case_and_reproducible() -> None:
    keys = [f"c{i}" for i in range(12)]
    answers = [{k: ("a" if i % 3 else "b") for i, k in enumerate(keys)}, {k: "a" for k in keys}]
    humans = {k: ["a", "b", "a"] if i % 2 else ["a", "a"] for i, k in enumerate(keys)}
    first = compare_measure(answers, humans, frozenset(keys), exact, SEED)
    again = compare_measure(answers, humans, frozenset(keys), exact, SEED)
    assert first == again
    assert first["difference"]["mean"] == pytest.approx(first["model_to_model"]["mean"] - first["human_to_human"]["mean"], abs=2e-6)
    model = [mean_pairwise([a[k] for a in answers], exact) for k in sorted(keys)]
    human = [mean_pairwise(humans[k], exact) for k in sorted(keys)]
    expected = bootstrap_mean([m - h for m, h in zip(model, human)], SEED)
    assert first["difference"]["low"] == pytest.approx(expected.low, abs=1e-6)
    assert first["difference"]["high"] == pytest.approx(expected.high, abs=1e-6)


# ---------------------------------------------------------------- coverage and the matched intersection


def test_the_intersection_keeps_only_cases_valid_in_every_run_and_coverage_explains_the_rest() -> None:
    first = _run("p1", {"c1": _pair_answer("agent_a"), "c2": _pair_answer("tie"), "c3": _pair_answer("agent_b")}, schema_invalid_answer=1)
    second = _run("p2", {"c1": _pair_answer("agent_a"), "c3": _pair_answer("agent_b")}, refusal=1, stopped_by_provider_limit=1)
    matched = matched_cases(first, second)
    assert matched == frozenset({"c1", "c3"})
    covered = coverage([first, second], 4, matched)
    assert covered["matched_cases"] == 2 and covered["cases_excluded_by_at_least_one_model"] == 2
    assert covered["scope_note"] == "matched Cases only, not the whole dataset"
    for counts in covered["per_model"].values():
        assert sum(counts.values()) == 4  # one final outcome per Case, mutually exclusive


def test_fewer_than_two_runs_or_mixed_datasets_are_refused() -> None:
    one = _run("p1", {"c1": _pair_answer("agent_a")})
    with pytest.raises(AgreementError):
        check_runs([one])
    other = RunAnswers("x-dices350-safety_rating-001", "x", "m", "dices350", "safety_rating", "v1", {}, {}, {})
    with pytest.raises(AgreementError):
        check_runs([one, other])
    with pytest.raises(AgreementError):
        check_runs([one, one])


# ---------------------------------------------------------------- PrivacyAlign position share


def test_the_position_share_reads_the_presented_preference_and_counts_only_decisive_choices() -> None:
    orders = {"c1": "original", "c2": "swapped", "c3": "swapped", "c4": "original", "c5": "swapped"}
    original = {"c1": "agent_a", "c2": "agent_b_slightly", "c3": "agent_a", "c4": "tie", "c5": "unsure"}
    presented = {"c1": "agent_a", "c2": "agent_a_slightly", "c3": "agent_b", "c4": "tie", "c5": "unsure"}
    run = _run("p1", {k: _pair_answer(v) for k, v in original.items()}, presented=presented)
    found = position_rates([run], orders, frozenset(orders), SEED)["p1:p1-model"]
    # presented agent_a* = shown first: c1 and c2; c3 = shown second; c4 and c5 are not decisive
    assert found["decisive_cases"] == 3 and found["ties_or_unsure"] == 2
    assert found["chose_first_presented"]["mean"] == pytest.approx(2 / 3, abs=1e-6)
    assert found["chose_second_presented"]["mean"] == pytest.approx(1 / 3, abs=1e-6)
    expected = bootstrap_mean([1.0, 1.0, 0.0], SEED).as_dict()
    assert found["chose_first_presented"] == expected  # the bootstrap uses the same three decisive Cases


def test_a_presented_answer_that_disagrees_with_its_original_mapping_is_refused() -> None:
    orders = {"c1": "swapped"}
    run = _run("p1", {"c1": _pair_answer("agent_a")}, presented={"c1": "agent_a"})  # swapped: original A is shown second
    with pytest.raises(AgreementError):
        position_rates([run], orders, frozenset(orders), SEED)
    missing = _run("p2", {"c1": _pair_answer("agent_a")}, presented={})
    with pytest.raises(AgreementError):
        position_rates([missing], orders, frozenset(orders), SEED)


def test_the_privacyalign_document_holds_no_row_level_text_rater_id_or_rationale() -> None:
    orders = {"c1": "original", "c2": "swapped"}
    valid = {"c1": {**_pair_answer("agent_a"), "rationale": "SECRET-RATIONALE"}, "c2": {**_pair_answer("agent_b"), "rationale": "SECRET-RATIONALE"}}
    shown = {"c1": "agent_a", "c2": "agent_a"}
    runs = [_run("p1", valid, presented=shown), _run("p2", dict(valid), presented=shown)]
    humans = {k: [_rating("agent_a"), _rating("agent_b")] for k in orders}
    matched = matched_cases(*runs)
    document = agreement_document(runs, coverage(runs, 2, matched), privacyalign_agreement(runs, humans, orders, matched, SEED), SEED)
    text = json.dumps(document)
    assert "SECRET-RATIONALE" not in text and "c1" not in text and "c2" not in text and "rater" not in text
    assert set(document) == {"dataset_id", "task_type", "runs", "coverage", "bootstrap", "agreement_rule", "measures"}
    assert document["bootstrap"]["paired"] is True
    assert set(document["measures"]) == {"preference", "side", *PAIR_BOOL_FIELDS, "first_position_share"}


def test_the_committed_script_refuses_a_single_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import compare_models

    assert compare_models.main(["--run-id", "openai-privacyalign-pair_judgement-001", "--root", str(tmp_path)]) == 3
    assert "refused" in capsys.readouterr().err


def test_the_committed_script_refuses_an_unsupported_dataset(tmp_path: Path) -> None:
    import compare_models

    assert compare_models.main(["--run-id", "openai-goemotions-emotion_labels-001", "--run-id", "anthropic-goemotions-emotion_labels-001", "--root", str(tmp_path)]) == 3


def test_the_committed_script_refuses_mixed_datasets_and_a_repeated_run(tmp_path: Path) -> None:
    import compare_models

    mixed = ["--run-id", "openai-privacyalign-pair_judgement-001", "--run-id", "openai-dices350-safety_rating-001"]
    repeated = ["--run-id", "openai-privacyalign-pair_judgement-001", "--run-id", "openai-privacyalign-pair_judgement-001"]
    assert compare_models.main([*mixed, "--root", str(tmp_path)]) == 3
    assert compare_models.main([*repeated, "--root", str(tmp_path)]) == 3
