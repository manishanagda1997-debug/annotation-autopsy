"""Synthetic Stage 5 prediction rows for the Stage 6 pattern tests. Every worker ID starts with ``synworker``."""

from __future__ import annotations

from annotation_autopsy.watch.input import PredictionRow

SECRET_REASON = "synthetic free-form reason never copied"


def rows() -> list[PredictionRow]:
    data = [
        ("synworker002", "T1", "fires", {"distinct_durations": 2, "records": 30, "frame": "W2-like frame"}),
        ("synworker001", "L2", "fires", {"agreement": 0.2, "distinct_labels": 2, "records": 30, "top_label_share": 0.95,
                                         "labels": ["never", "copied"], "flagged": True}),
        ("synworker001", "A1", "fires", {"tasks": 30, "tasks_with_signals": 9}),
        ("synworker003", "A1", "does_not_fire", {"tasks": 30, "tasks_with_signals": 0}),
        ("synworker003", "W2", "insufficient_data", {"records": 3}),
        ("synworker004", "T3", "unavailable", {}),
        ("synworker002", "W2", "fires", {"distinct_reasons": 1, "records": 30, "top_reason_share": 1.0, "frame": "x"}),
    ]
    return [PredictionRow(i + 2, w, c, s, v) for i, (w, c, s, v) in enumerate(data)]
