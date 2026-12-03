"""Constructed score inputs for the Stage 6 model-match tests. Every score is invented; none comes from Stage 4."""

from __future__ import annotations

from annotation_autopsy.watch.formats import ScoreInput


def ref(n: int) -> str:
    return f"{n:064x}"


def score_input(scores: list[float], *, tasks: int = 20, others: int = 3, cohort: str = "evaluation",
                config: str = "c" * 64, target_tasks: int | None = None) -> ScoreInput:
    candidates = [{"annotator_ref": ref(i + 1), "adjusted_score": s,
                   "eligible_task_count": (target_tasks if (i == 0 and target_tasks is not None) else tasks),
                   "min_other_annotators": others} for i, s in enumerate(scores)]
    return ScoreInput.model_validate({
        "format_id": "annotation-autopsy-watch-score-input", "format_version": "1.0", "dataset_code": "simulation",
        "cohort_code": cohort, "task_type": "safety_rating", "scorer_id": "constructed-scorer", "scorer_sha256": "d" * 64,
        "match_configuration_sha256": config, "candidates": candidates})
