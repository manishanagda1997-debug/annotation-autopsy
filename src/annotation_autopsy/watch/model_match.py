"""Adjusted model-match threshold (design section 3.2; Requirement 5).

Stage 6 never computes an adjusted score and never reads Stage 4 files. It accepts only an explicit score input
(``annotation-autopsy-watch-score-input``) whose candidates share one dataset, cohort, task type, scorer and
configuration hash. For each target, eligible comparators are the other candidates with at least 15 eligible tasks
and at least 3 other annotators on every eligible task; at least 20 are required. The threshold is the score at the
one-based position ceiling(0.95 x comparator count) of the ascending comparator scores, and a flag needs a target
score strictly greater than it. Similarity is supporting evidence only; it never shows AI use.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from annotation_autopsy.watch.formats import Flag, ModelMatchAvailability, ScoreCandidate, ScoreInput
from annotation_autopsy.watch.identity import References

MIN_TASKS, MIN_OTHERS, MIN_COMPARATORS, PERCENTILE = 15, 3, 20, 0.95
UNAVAILABLE = ModelMatchAvailability(status="unavailable", reason="no_per_annotator_score_input")
SUPPORTS = "The annotator's answers matched model answers more closely than most comparable annotators in this group."
CANNOT_ESTABLISH = ("Answer similarity is supporting evidence only. It does not establish AI use, intent, misconduct, the "
                    "source of any text or a final decision.")


def eligible(candidate: ScoreCandidate) -> bool:
    return candidate.eligible_task_count >= MIN_TASKS and candidate.min_other_annotators >= MIN_OTHERS


def nearest_rank_threshold(scores: Sequence[float]) -> float:
    """The score at one-based position ceiling(0.95 x n) of the ascending scores."""
    if not scores:
        raise ValueError("no comparator scores")
    ordered = sorted(scores)
    return ordered[math.ceil(PERCENTILE * len(ordered)) - 1]


def group_key(score_input: ScoreInput) -> tuple[str, ...]:
    return (score_input.dataset_code, score_input.cohort_code, score_input.task_type, score_input.scorer_id,
            score_input.scorer_sha256, score_input.match_configuration_sha256)


def evaluate(inputs: Sequence[ScoreInput] | None, refs: References) -> tuple[ModelMatchAvailability, list[Flag]]:
    """Flags per group, compared only within one group. No input, or an ambiguous one, means unavailable."""
    if not inputs:
        return UNAVAILABLE, []
    keys = [group_key(i) for i in inputs]
    if len(set(keys)) != len(keys):
        return ModelMatchAvailability(status="unavailable", reason="duplicate_score_group"), []
    flags: list[Flag] = []
    for score_input in inputs:
        if len({c.annotator_ref for c in score_input.candidates}) != len(score_input.candidates):
            return ModelMatchAvailability(status="unavailable", reason="duplicate_candidate"), []
        for target in score_input.candidates:  # input order, never a reference, decides the order
            if not eligible(target):
                continue
            comparators = [c.adjusted_score for c in score_input.candidates if c is not target and eligible(c)]
            if len(comparators) < MIN_COMPARATORS:
                continue
            threshold = nearest_rank_threshold(comparators)
            if not target.adjusted_score > threshold:
                continue
            flags.append(Flag(
                format_id="annotation-autopsy-watch-flag", format_version="1.0",
                flag_ref=refs.ref("flag", f"{target.annotator_ref}/model_match/{score_input.scorer_id}/"
                                          f"{score_input.match_configuration_sha256}"),
                annotator_ref=target.annotator_ref, dataset_code=score_input.dataset_code, cohort_code=score_input.cohort_code,
                signal_type="model_match", signal_code=None, rule_version=None, evidence_refs=[],
                evidence_metrics={"adjusted_score": target.adjusted_score, "threshold": threshold,
                                  "comparator_count": len(comparators), "eligible_task_count": target.eligible_task_count},
                task_expectation="unavailable", supports=SUPPORTS, cannot_establish=CANNOT_ESTABLISH,
                outcome_status="awaiting_human_outcome", scorer_id=score_input.scorer_id,
                match_configuration_sha256=score_input.match_configuration_sha256))
    return ModelMatchAvailability(status="available", reason=None), flags
