"""Stage 6 task 6: adjusted model-match threshold (constructed scores only)."""

from __future__ import annotations

import math

from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.model_match import UNAVAILABLE, evaluate, nearest_rank_threshold
from tests.fixtures.watch_model_match import ref, score_input

REFS = References(Salt("made-up-test-salt-mmmmmmmmmmmmmmmmmmmmmmmmmmmm"), "v1")
COMPARATORS = [float(i) for i in range(1, 21)]  # 20 comparators scoring 1..20


def test_nearest_rank_95_uses_ceiling_index() -> None:
    assert nearest_rank_threshold(COMPARATORS) == COMPARATORS[math.ceil(0.95 * 20) - 1] == 19.0
    assert nearest_rank_threshold([float(i) for i in range(1, 22)]) == 20.0  # ceil(19.95) = 20


def target_flags(flags):  # noqa: ANN001, ANN201
    return [f for f in flags if f.annotator_ref == ref(1)]


def test_equal_to_threshold_does_not_fire() -> None:
    _, flags = evaluate([score_input([19.0, *COMPARATORS])], REFS)
    assert target_flags(flags) == []
    availability, flags = evaluate([score_input([19.5, *COMPARATORS])], REFS)
    assert availability.status == "available" and [f.evidence_metrics["threshold"] for f in target_flags(flags)] == [19.0]
    flag = target_flags(flags)[0]
    assert flag.evidence_metrics["comparator_count"] == 20 and flag.scorer_id == "constructed-scorer"
    assert flag.match_configuration_sha256 == "c" * 64 and flag.task_expectation == "unavailable"


def test_all_minimums_are_required() -> None:
    assert evaluate([score_input([99.0, *COMPARATORS[:-1]])], REFS)[1] == []  # 19 comparators
    assert evaluate([score_input([99.0, *COMPARATORS], target_tasks=14)], REFS)[1] == []  # 14 tasks
    assert evaluate([score_input([99.0, *COMPARATORS], others=2)], REFS)[1] == []  # 2 other annotators


def test_cohort_and_hash_groups_do_not_mix() -> None:
    high = score_input([99.0, *COMPARATORS[:10]], cohort="evaluation")
    rest = score_input([*COMPARATORS[10:], 0.5, 0.6], cohort="development")
    assert evaluate([high, rest], REFS)[1] == []  # neither group alone has 20 comparators
    other_hash = score_input([99.0, *COMPARATORS], config="e" * 64)
    same = score_input([99.0, *COMPARATORS])
    flags = target_flags(evaluate([same, other_hash], REFS)[1])
    assert sorted(f.match_configuration_sha256 for f in flags) == ["c" * 64, "e" * 64]
    assert evaluate([same, same], REFS)[0].reason == "duplicate_score_group"


def test_current_stage4_input_is_unavailable() -> None:
    assert evaluate(None, REFS) == (UNAVAILABLE, [])
    assert UNAVAILABLE.status == "unavailable" and UNAVAILABLE.reason == "no_per_annotator_score_input"


def test_model_match_does_not_claim_ai_use() -> None:
    flag = target_flags(evaluate([score_input([99.0, *COMPARATORS])], REFS)[1])[0]
    assert "does not establish AI use" in flag.cannot_establish and "AI" not in flag.supports
