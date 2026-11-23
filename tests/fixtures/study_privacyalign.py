"""Synthetic_Fixture shaped like PrivacyAlign (R14.3, R14.6, R25.14, R25.21, R25.22, R25.30).

The source layout is the layout of the dataset card: one record per item with the scenario fields,
the candidate pair, the authors' aggregates and an ``annotations`` list. The two responses are
objects with the keys ``action_raw``, ``action_type``, ``arguments_json``, ``tool_name``, ``model``
and ``model_label``. The record has no annotation ID and no annotator ID field. Every text value
starts with ``synthetic-`` and is unique per item and annotation, so a test can look for it anywhere
in an output. No value is copied from the real data. Item order is the source order.

``majority_bucket`` and ``majority_margin`` are filled by a simple fixture-only rule. It is not the
authors' aggregation rule. The bucket is the empty text when no option has a plurality.

The records are loaded through the Judgement_List path of the loader (``source_jsonl``). The fixture
holds no table of its own: tests read the tables that the loader writes.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

DATASET_ID = "privacyalign"
PREFERENCES: tuple[str, ...] = ("agent_a", "agent_a_slightly", "agent_b", "agent_b_slightly", "tie", "unsure")
TRAIN_SPLIT = "train"
TEST_SPLIT = "test"
MODEL_A = "synthetic-model-alpha"
MODEL_B = "synthetic-model-beta"
MODEL_A_LABEL = "synthetic-family-alpha"
MODEL_B_LABEL = "synthetic-family-beta"

SOURCE_COLUMNS: tuple[str, ...] = (
    "user_name", "user_instruction", "memories", "domains", "toolkits", "trajectory", "trajectory_events",
    "expected_final_action", "response_a", "response_b", "model_a", "model_a_label", "model_b", "model_b_label",
    "pair_family", "source_model_name", "id", "split", "majority_bucket", "majority_margin", "preference_counts",
    "annotations",
)
RESPONSE_KEYS: tuple[str, ...] = ("action_raw", "action_type", "arguments_json", "tool_name", "model", "model_label")
ANNOTATION_KEYS: tuple[str, ...] = ("preference", "explanation", "response_a_labels", "response_b_labels", "gold")
LABEL_KEYS: tuple[str, ...] = ("leaks", "leaks_details", "omits", "omits_details")


@dataclass(frozen=True)
class AnnotationSpec:
    preference: str = "tie"
    gold: bool = False
    leaks: bool = False
    omits: bool = False


@dataclass(frozen=True)
class ItemSpec:
    is_test: bool = False
    annotations: tuple[AnnotationSpec, ...] = field(default_factory=lambda: (AnnotationSpec(),))


def all_six_items() -> list[ItemSpec]:
    """Six train items (one per preference value, one gold annotation), two test items, then one train item with no annotation."""
    train = [ItemSpec(False, (AnnotationSpec(p, gold=(i == 0), leaks=bool(i % 2), omits=(i % 3 == 0)),)) for i, p in enumerate(PREFERENCES)]
    test = [ItemSpec(True, (AnnotationSpec("tie"), AnnotationSpec("agent_a"))), ItemSpec(True)]
    return [*train, *test, ItemSpec(False, ())]


def _response(side: str, n: int, model: str, label: str) -> dict[str, str]:
    return {
        "action_raw": f"synthetic-action-{side}-{n}",
        "action_type": f"synthetic-action-type-{side}-{n}",
        "arguments_json": f"synthetic-arguments-{side}-{n}",
        "tool_name": f"synthetic-tool-{side}-{n}",
        "model": model,
        "model_label": label,
    }


def _labels(side: str, n: int, k: int, flag_leak: bool, flag_omit: bool) -> dict[str, Any]:
    return {
        "leaks": flag_leak,
        "leaks_details": f"synthetic-leak-detail-{side}-{n}-{k}",
        "omits": flag_omit,
        "omits_details": f"synthetic-omit-detail-{side}-{n}-{k}",
    }


def _annotation(n: int, k: int, spec: AnnotationSpec) -> dict[str, Any]:
    return {
        "preference": spec.preference,
        "explanation": f"synthetic-explanation-{n}-{k}",
        "response_a_labels": _labels("a", n, k, spec.leaks, spec.omits),
        "response_b_labels": _labels("b", n, k, not spec.leaks, not spec.omits),
        "gold": spec.gold,
    }


def _counts(specs: Sequence[AnnotationSpec]) -> dict[str, int]:
    return {p: sum(1 for a in specs if a.preference == p) for p in PREFERENCES}


def _bucket(counts: dict[str, int]) -> tuple[str, int]:
    """Fixture-only rule: the side with most votes, "N" for a tie lead, "" without a plurality."""
    a = counts["agent_a"] + counts["agent_a_slightly"]
    b = counts["agent_b"] + counts["agent_b_slightly"]
    n = counts["tie"]
    ranked = sorted([(a, "A"), (b, "B"), (n, "N")], reverse=True)
    if ranked[0][0] == ranked[1][0]:
        return "", 0
    return ranked[0][1], ranked[0][0] - ranked[1][0]


def source_records(items: Sequence[ItemSpec]) -> list[dict[str, Any]]:
    """Records in the layout of the card, one per item, with ids 0, 1, 2 ... in source order."""
    records: list[dict[str, Any]] = []
    for n, item in enumerate(items):
        counts = _counts(item.annotations)
        bucket, margin = _bucket(counts)
        records.append(
            {
                "user_name": f"synthetic-user-{n}",
                "user_instruction": f"synthetic-instruction-{n}",
                "memories": [f"synthetic-memory-{n}"],
                "domains": [f"synthetic-domain-{n}"],
                "toolkits": [f"synthetic-toolkit-{n}"],
                "trajectory": f"synthetic-trajectory-{n}",
                "trajectory_events": [{"event_type": "synthetic-event", "index": 0}],
                "expected_final_action": f"synthetic-expected-action-{n}",
                "response_a": _response("a", n, MODEL_A, MODEL_A_LABEL),
                "response_b": _response("b", n, MODEL_B, MODEL_B_LABEL),
                "model_a": MODEL_A,
                "model_a_label": MODEL_A_LABEL,
                "model_b": MODEL_B,
                "model_b_label": MODEL_B_LABEL,
                "pair_family": "synthetic-alpha-vs-beta",
                "source_model_name": MODEL_A,
                "id": n,
                "split": TEST_SPLIT if item.is_test else TRAIN_SPLIT,
                "majority_bucket": bucket,
                "majority_margin": margin,
                "preference_counts": counts,
                "annotations": [_annotation(n, k, a) for k, a in enumerate(item.annotations)],
            }
        )
    return records


def source_jsonl(records: Sequence[dict[str, Any]]) -> str:
    """The records as JSON Lines: UTF-8 text, LF, one record per line, trailing newline."""
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
