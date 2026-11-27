"""The safe run summary that is committed (design "Records", D18).

It holds counts, token totals, cost, elapsed-time quantiles, status counts, the list hashes of the Prompt_Hash
and raw-response hash values, and the template and manifest versions. It holds no dataset text, no prompt, no
response, no Case_Key and no answer. The elapsed time is client-observed (Requirement 7, criterion 3).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.model_answers.gates import SUMMARY_DIR

SUMMARY_VERSION: Final[str] = "run-summary-v1"


def list_hash(values: Sequence[str]) -> str:
    """SHA-256 of the sorted, newline-joined values."""
    return hashlib.sha256("\n".join(sorted(values)).encode("utf-8")).hexdigest()


def _quantile(sorted_values: Sequence[float], share: float) -> float | None:
    """Nearest-rank quantile of an already sorted list, or ``None`` for an empty list."""
    if not sorted_values:
        return None
    return sorted_values[max(0, math.ceil(share * len(sorted_values)) - 1)]


def _total(records: Sequence[Mapping[str, Any]], name: str) -> int:
    return sum(r[name] for r in records if isinstance(r[name], int))


def build_run_summary(
    records: Sequence[Mapping[str, Any]],
    *,
    run_id: str,
    manifest_sha256: str,
    manifest_version: str,
    template_version: str,
    cases_in_manifest: int,
    cases_reused: int = 0,
    cases_without_input: int = 0,
) -> dict[str, Any]:
    """The summary of the attempts of one run."""
    elapsed = sorted(float(r["client_observed_elapsed_ms"]) for r in records if r["client_observed_elapsed_ms"] is not None)
    prompts = [r["prompt_sha256"] for r in records]
    responses = [r["raw_response_sha256"] for r in records if r["raw_response_sha256"] is not None]
    return {
        "summary_version": SUMMARY_VERSION,
        "run_id": run_id,
        "template_version": template_version,
        "manifest_version": manifest_version,
        "manifest_sha256": manifest_sha256,
        "cases_in_manifest": cases_in_manifest,
        "cases_reused_without_request": cases_reused,
        "cases_without_case_input": cases_without_input,
        "attempts": len(records),
        "status_counts": dict(sorted(Counter(r["status"] for r in records).items())),
        "error_class_counts": dict(sorted(Counter(r["error_class"] for r in records if r["error_class"]).items())),
        "usage_missing_count": sum(1 for r in records if r["usage_missing"]),
        "input_tokens_total": _total(records, "input_tokens"),
        "output_tokens_total": _total(records, "output_tokens"),
        "reasoning_tokens_total": _total(records, "reasoning_tokens"),
        "cost_usd_total": round(math.fsum(r["cost_usd"] for r in records if isinstance(r["cost_usd"], int | float)), 9),
        "client_observed_elapsed_ms": {
            "count": len(elapsed),
            "min": elapsed[0] if elapsed else None,
            "median": _quantile(elapsed, 0.5),
            "p90": _quantile(elapsed, 0.9),
            "max": elapsed[-1] if elapsed else None,
        },
        "prompt_sha256_list_sha256": list_hash(prompts),
        "raw_response_sha256_list_sha256": list_hash(responses),
        "settings_sha256_values": sorted({r["settings_sha256"] for r in records}),
    }


def summary_bytes(summary: Mapping[str, Any]) -> bytes:
    return (json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_run_summary(root: Path, summary: Mapping[str, Any]) -> Path:
    """Write ``data/model_answers/summaries/<run_id>.json``. The summary of one run is replaced by its newer self."""
    target = root / SUMMARY_DIR / f"{summary['run_id']}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(target, summary_bytes(summary))
    return target
