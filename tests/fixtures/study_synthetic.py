"""Synthetic study-document builders (documents only, no rows, no real strings).

Every free-text value starts with ``synthetic-``. Each ``*_data`` builder returns a plain
dict that accepts keyword overrides, so a test can plant a defect before validation.
The matching model builder validates the dict.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from annotation_autopsy.ingest.study.docs import (
    GROUP_LEVEL_STATEMENT,
    DatasetRecord,
    HashRecord,
    PinFile,
    SampleGenerationRecord,
    SamplingPlan,
    ScopeDecision,
    SplitGenerationRecord,
    SplitPlan,
)

SHA_A: str = "a" * 64
SHA_B: str = "b" * 64
REVISION: str = "content-sha256:" + SHA_A


def _with(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    return {**base, **overrides}


def licence_entry_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "entry_id": "synthetic-entry-1",
        "licence_id": "synthetic-licence",
        "covers": ["synthetic-group-1"],
        "source_url": "synthetic-url",
        "checked_on": "synthetic-date",
        "recorded_by": "synthetic-owner",
        "recorded_on": "synthetic-date",
        "attribution": "synthetic-attribution",
        "status": "unconfirmed",
    }
    return _with(base, overrides)


def worker_id_basis_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "author_source": "synthetic-source",
        "location": "synthetic-location",
        "id_classification": "pseudonymous",
        "licence_entry": "synthetic-entry-1",
        "route": "hash_only",
        "owner_approval": None,
    }
    return _with(base, overrides)


def dataset_record_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "dataset_id": "synthetic-dataset",
        "revision": REVISION,
        "release_date": {"value": "synthetic-date", "source": "synthetic-source"},
        "collection_period": {"value": "synthetic-period", "author_source": "synthetic-source"},
        "instructions": {
            "kind": "reconstructed",
            "summary": "synthetic-summary",
            "author_source": None,
            "location": None,
            "sources": [{"source": "synthetic-source", "parts_taken": "synthetic-parts"}],
        },
        "annotators": {"description": "synthetic-description", "reported_count": 3, "author_source": "synthetic-source"},
        "uncertainties": [{"id": "synthetic-u1", "item": "synthetic-item", "text": "synthetic-text", "acknowledged": None}],
        "author_figures": [
            {
                "figure_id": "synthetic-f1",
                "value": 10,
                "unit": "synthetic-unit",
                "version": "synthetic-version",
                "author_source": "synthetic-source",
                "definition_status": "checked",
            }
        ],
        "licence_entries": [licence_entry_data()],
        "human_reasons": {"state": "unconfirmed", "author_source": "synthetic-source"},
        "worker_id_basis": worker_id_basis_data(),
        "timing": [{"field": "synthetic-field", "meaning": "synthetic-meaning", "unit": "ms", "author_source": "synthetic-source"}],
        "missing_reasons": [{"field": "synthetic-field", "reason": "synthetic-reason", "author_source": "synthetic-source"}],
        "required_output_labels": ["synthetic-label"],
        "strata_forbidden": [],
        "revision_note": "synthetic-note",
    }
    return _with(base, overrides)


def group_level_basis_data(**overrides: Any) -> dict[str, Any]:
    return _with({"statement": GROUP_LEVEL_STATEMENT}, overrides)


def scope_file_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "path": "synthetic/file.csv",
        "role": "collect",
        "group": "synthetic-group-1",
        "format": "csv",
        "delimiter": ",",
        "licence_entries": ["synthetic-entry-1"],
        "approval_required_for_download": False,
        "approval": None,
        "reason": None,
    }
    return _with(base, overrides)


def scope_decision_data(**overrides: Any) -> dict[str, Any]:
    excluded = scope_file_data(path="synthetic/skip.csv", role="exclude", licence_entries=[], reason="synthetic-reason")
    base = {
        "scope_version": "scope-v1",
        "source_type": "synthetic-source-type",
        "files": [scope_file_data(), excluded],
        "allowed_redirect_hosts": [],
    }
    return _with(base, overrides)


def pin_entry_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "path": "synthetic/file.csv",
        "url": "synthetic-url",
        "size": 3,
        "sha256": SHA_B,
        "sha256_label": "computed_by_download",
        "identifiers": [{"type": "lfs_sha256", "value": SHA_B}],
        "unclassified": [{"kind": "etag", "value": "synthetic-etag"}],
        "url_check": "no_query",
        "revision": REVISION,
    }
    return _with(base, overrides)


def pin_file_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "pin_version": "pin-v1",
        "scope_version": "scope-v1",
        "status": "proposed",
        "revision_kind": "content_pinned",
        "revision": REVISION,
        "manifest_format": "snapshot-manifest-v1",
        "revision_note": "synthetic-note",
        "capture": {"captured_at_utc": "synthetic-time", "tool_revision": "synthetic-rev", "captured_by": "synthetic-person"},
        "allowed_redirect_hosts": [],
        "approval": {
            "by": None,
            "date": None,
            "approved_revision": None,
            "confirmed_query_urls": [],
            "approved_pin_sha256": None,
        },
        "entries": [pin_entry_data()],
    }
    return _with(base, overrides)


def sampling_plan_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "plan_kind": "sampling",
        "plan_version": "sampling-v1",
        "dataset_id": "synthetic-dataset",
        "method": "sha256-order-v1",
        "task_sample": {
            "seed": 1,
            "sample_size": 4,
            "strata_fields": ["synthetic-field"],
            "eligible_rule": {"require_fields": []},
            "allocation": "equal",
            "development_splits": [],
        },
        "worker_sample": {"seed": 2, "per_group": {"low": 1, "medium": 1, "high": 1}},
        "volume_group_rule": {"kind": "terciles", "low_max": None, "medium_max": None, "tie_rule": "boundary_value_to_lower_group"},
        "final_comparison_sample": {"enabled": False, "final_splits": []},
    }
    return _with(base, overrides)


def split_plan_data(**overrides: Any) -> dict[str, Any]:
    base = {
        "plan_kind": "split",
        "plan_version": "split-v1",
        "dataset_id": "synthetic-dataset",
        "method": "sha256-order-v1",
        "seed": 3,
        "sampling_plan_version": "sampling-v1",
        "volume_group_rule": {"kind": "terciles", "tie_rule": "boundary_value_to_lower_group"},
        "odd_count_rule": "first_odd_group_extra_to_development_then_alternate",
    }
    return _with(base, overrides)


def generation_record_data(plan_version: str = "sampling-v1", **overrides: Any) -> dict[str, Any]:
    base = {
        "schema_version": 1,
        "dataset_id": "synthetic-dataset",
        "plan_version": plan_version,
        "plan_sha256": SHA_A,
        "generation_base_revision": "synthetic-rev",
        "generated_at_utc": "2025-01-01T00:00:00Z",
        "entries": [{"file": "synthetic_file.json", "sha256": SHA_B, "seed": 1}],
    }
    return _with(base, overrides)


def dataset_record(**overrides: Any) -> DatasetRecord:
    return DatasetRecord.model_validate(dataset_record_data(**overrides))


def scope_decision(**overrides: Any) -> ScopeDecision:
    return ScopeDecision.model_validate(scope_decision_data(**overrides))


def pin_file(**overrides: Any) -> PinFile:
    return PinFile.model_validate(pin_file_data(**overrides))


def sampling_plan(**overrides: Any) -> SamplingPlan:
    return SamplingPlan.model_validate(sampling_plan_data(**overrides))


def split_plan(**overrides: Any) -> SplitPlan:
    return SplitPlan.model_validate(split_plan_data(**overrides))


def hash_record(**overrides: Any) -> HashRecord:
    return HashRecord.model_validate(generation_record_data(**overrides))


def split_generation_record(**overrides: Any) -> SplitGenerationRecord:
    return SplitGenerationRecord.model_validate(generation_record_data("split-v1", **overrides))


def sample_generation_record(**overrides: Any) -> SampleGenerationRecord:
    return SampleGenerationRecord.model_validate(generation_record_data(**overrides))


# ---------------------------------------------------------------- PrivacyAlign-shaped rows (task 9.2)

PRIVACYALIGN_PREFERENCES: tuple[str, ...] = ("agent_a", "agent_a_slightly", "agent_b", "agent_b_slightly", "tie", "unsure")
PRIVACYALIGN_TRAIN_SPLIT = "train"
PRIVACYALIGN_TEST_SPLIT = "test"
PRIVACYALIGN_MODEL_A = "synthetic-model-alpha"
PRIVACYALIGN_MODEL_B = "synthetic-model-beta"

PrivacyAlignTable = tuple[tuple[str, ...], tuple[tuple[str | None, ...], ...]]


def privacyalign_items(specs: list[tuple[bool, int, bool, bool, bool]]) -> list[dict[str, str | None]]:
    """One source row per spec ``(is_test, preference_index, has_leak, gold, has_reason)``.

    Every text value is unique per row and starts with ``synthetic-``, so a test can look for a
    value anywhere in a built output. Row order is the source order.
    """
    items: list[dict[str, str | None]] = []
    for n, (is_test, pref, has_leak, gold, has_reason) in enumerate(specs):
        items.append(
            {
                "task_id": f"synthetic-pa-{n}",
                "author_split": PRIVACYALIGN_TEST_SPLIT if is_test else PRIVACYALIGN_TRAIN_SPLIT,
                "preference": PRIVACYALIGN_PREFERENCES[pref % len(PRIVACYALIGN_PREFERENCES)],
                "leak_label": f"synthetic-leak-{n}" if has_leak else "none",
                "leak_detail": f"synthetic-leakdetail-{n}",
                "omission_label": f"synthetic-omit-{n}",
                "omission_detail": f"synthetic-omitdetail-{n}",
                "gold": "true" if gold else "false",
                "model_a": PRIVACYALIGN_MODEL_A,
                "model_b": PRIVACYALIGN_MODEL_B,
                "reason": f"synthetic-reason-{n}" if has_reason else None,
                "task_info": f"synthetic-info-{n}",
                "response_a": f"synthetic-resp-a-{n}",
                "response_b": f"synthetic-resp-b-{n}",
            }
        )
    return items


def _table(items: list[dict[str, str | None]], columns: tuple[str, ...]) -> PrivacyAlignTable:
    return columns, tuple(tuple(item[c] for c in columns) for item in items)


def privacyalign_tables(items: list[dict[str, str | None]]) -> dict[str, PrivacyAlignTable]:
    """Shared table (task, preference as label value, reason) and the Linked_Tables of R25.4, 25.8, 25.9, 25.11."""
    return {
        "shared": _table(items, ("task_id", "preference", "reason")),
        "split": _table(items, ("task_id", "author_split")),
        "leak_omission": _table(items, ("task_id", "leak_label", "leak_detail", "omission_label", "omission_detail")),
        "gold": _table(items, ("task_id", "gold")),
        "models": _table(items, ("task_id", "model_a", "model_b")),
    }


# ---------------------------------------------------------------- PrivacyAlign-shaped nested items (task 9.8)


def privacyalign_nested_items(annotation_counts: Sequence[int]) -> list[dict[str, Any]]:
    """One source item per count, each with that many entries in its nested ``annotations`` list.

    A count of 0 gives an empty list. Item fields: ``item_id``, ``user_instruction``, ``domains``,
    ``response_a`` and ``response_b`` (objects with ``action_raw`` and sibling sub-fields),
    ``model_a``, ``model_b``, ``author_split`` and ``pref_bucket`` (a value derived from the
    annotations). Annotation fields: ``preference``, ``explanation`` and ``gold``. Every text value
    is unique and starts with ``synthetic-``, so a test can look for a value in any output.
    """
    items: list[dict[str, Any]] = []
    for n, count in enumerate(annotation_counts):
        items.append(
            {
                "item_id": f"synthetic-pa-{n}",
                "user_instruction": f"synthetic-instruction-{n}",
                "domains": f"synthetic-domain-{n}",
                "response_a": {
                    "action_raw": f"synthetic-action-a-{n}",
                    "thought": f"synthetic-thought-a-{n}",
                    "step_count": 3,
                },
                "response_b": {
                    "action_raw": f"synthetic-action-b-{n}",
                    "thought": f"synthetic-thought-b-{n}",
                    "step_count": 4,
                },
                "model_a": PRIVACYALIGN_MODEL_A,
                "model_b": PRIVACYALIGN_MODEL_B,
                "author_split": PRIVACYALIGN_TEST_SPLIT if n % 3 == 2 else PRIVACYALIGN_TRAIN_SPLIT,
                "pref_bucket": f"synthetic-bucket-{n}",
                "annotations": [
                    {
                        "preference": PRIVACYALIGN_PREFERENCES[(n + i) % len(PRIVACYALIGN_PREFERENCES)],
                        "explanation": f"synthetic-explanation-{n}-{i}",
                        "gold": "true" if (n + i) % 2 == 0 else "false",
                    }
                    for i in range(count)
                ],
            }
        )
    return items
