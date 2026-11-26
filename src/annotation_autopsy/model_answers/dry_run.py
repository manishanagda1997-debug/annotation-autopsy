"""The Dry_Run (Requirement 9, criterion 3). No network, no key, no request.

For every Case of every manifest the prompt is rendered once by the function the caller passes in (the text
does not depend on the provider), its input tokens are estimated, and for every provider the maximum cost
``input tokens x input price + maximum output tokens x output price`` is computed. The report totals the
first attempts against the Planned_Budget and the Hard_Cap and lists the longest prompts. The summary file
holds counts, token totals, costs and Case_Keys, and no prompt text.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.model_answers.budget import ESTIMATE_METHOD, BudgetError, estimate_tokens, max_cost
from annotation_autopsy.model_answers.config import (
    CONTINGENCY_RESERVE_USD,
    HARD_CAP_USD,
    PLANNED_BUDGET_USD,
    PriceRecord,
    ProviderName,
)
from annotation_autopsy.model_answers.context_window import price_for, prompt_text
from annotation_autopsy.model_answers.requests.render import RenderedPrompt

REPORT_VERSION: Final[str] = "dry-run-v1"
LONGEST_PROMPTS: Final[int] = 10

Renderer = Callable[[str, str, str], RenderedPrompt]
"""``render(dataset_id, task_type, case_key)`` returns the Rendered_Prompt of one Case."""

OutputLimits = Mapping[tuple[ProviderName, str], int]
"""Maximum output tokens per ``(provider, task_type)``."""


def _case_list(manifest: Mapping[str, Any]) -> tuple[str, str, list[str]]:
    try:
        dataset_id, task_type, keys = manifest["dataset_id"], manifest["task_type"], manifest["case_keys"]
    except KeyError as exc:
        raise BudgetError(f"a manifest has no {exc.args[0]!r}") from exc
    if not isinstance(keys, list) or any(not isinstance(k, str) for k in keys):
        raise BudgetError("manifest case_keys must be a list of text")
    return str(dataset_id), str(task_type), list(keys)


def _limit(limits: OutputLimits, provider: ProviderName, task_type: str) -> int:
    value = limits.get((provider, task_type))
    if value is None or isinstance(value, bool) or value <= 0:
        raise BudgetError(f"no approved output limit for {provider} and {task_type}")
    return value


def run_dry_run(
    manifests: Sequence[Mapping[str, Any]],
    render: Renderer,
    models: Mapping[ProviderName, str],
    prices: Iterable[PriceRecord],
    output_limits: OutputLimits,
    *,
    planned_budget: float = PLANNED_BUDGET_USD,
    hard_cap: float = HARD_CAP_USD,
    contingency_reserve: float = CONTINGENCY_RESERVE_USD,
    longest: int = LONGEST_PROMPTS,
) -> dict[str, Any]:
    """Render, estimate and price every Case for every provider, and build the report."""
    records = list(prices)
    priced = {p: price_for(records, p, m) for p, m in sorted(models.items())}
    cells: dict[tuple[str, str, str], dict[str, Any]] = {}
    prompts: list[dict[str, Any]] = []
    for manifest in manifests:
        dataset_id, task_type, keys = _case_list(manifest)
        for key in keys:
            tokens = estimate_tokens(prompt_text(render(dataset_id, task_type, key)))
            prompts.append({"dataset_id": dataset_id, "task_type": task_type, "case_key": key, "estimated_input_tokens": tokens})
            for provider, price in priced.items():
                out = _limit(output_limits, provider, task_type)
                cell = cells.setdefault(
                    (provider, dataset_id, task_type),
                    {
                        "provider": provider,
                        "model_id": models[provider],
                        "dataset_id": dataset_id,
                        "task_type": task_type,
                        "requests": 0,
                        "estimated_input_tokens": 0,
                        "max_output_tokens": 0,
                        "_costs": [],
                    },
                )
                cell["requests"] += 1
                cell["estimated_input_tokens"] += tokens
                cell["max_output_tokens"] += out
                cell["_costs"].append(max_cost(tokens, out, price))
    rows = []
    for _, cell in sorted(cells.items()):
        costs = cell.pop("_costs")
        rows.append({**cell, "max_cost_usd": round(math.fsum(costs), 6)})
    total = round(math.fsum(r["max_cost_usd"] for r in rows), 6)
    ordered = sorted(prompts, key=lambda p: (-p["estimated_input_tokens"], p["dataset_id"], p["task_type"], p["case_key"]))
    return {
        "report_version": REPORT_VERSION,
        "estimate_method": dict(ESTIMATE_METHOD),
        "limits_usd": {"hard_cap": hard_cap, "planned_budget": planned_budget, "contingency_reserve": contingency_reserve},
        "rows": rows,
        "totals": {
            "planned_requests": sum(r["requests"] for r in rows),
            "estimated_input_tokens": sum(r["estimated_input_tokens"] for r in rows),
            "max_output_tokens": sum(r["max_output_tokens"] for r in rows),
            "max_cost_usd": total,
            "within_planned_budget": total <= planned_budget,
            "planned_budget_margin_usd": round(planned_budget - total, 6),
            "within_hard_cap": total <= hard_cap,
            "hard_cap_margin_usd": round(hard_cap - total, 6),
        },
        "longest_prompts": ordered[:longest],
    }


def summary_bytes(report: Mapping[str, Any]) -> bytes:
    return (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_summary(report: Mapping[str, Any], path: Path) -> Path:
    """Write the committed summary of counts and costs. The caller chooses the path; no default file is written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, summary_bytes(report))
    return path
