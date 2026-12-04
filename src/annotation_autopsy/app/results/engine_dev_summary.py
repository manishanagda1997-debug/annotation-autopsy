"""Published_Summary_Page loader (app-results Requirement 12, design section 10a).

One Validation_Unit over ``results/engine/dev_metrics.json`` only. No Run_Record, per-case record, dossier, call record,
case input or configurations file is opened, so nothing here checks or claims to verify the run records behind the
figures. Each configuration's block is returned as recorded, without its ``run_id``; no value is rounded, recomputed
or relabelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annotation_autopsy.app.results.engine_dev import METRICS
from annotation_autopsy.app.results.sources import Unit, read_json

FORMAT_CHECK = "does not follow the metrics format"


@dataclass(frozen=True)
class PublishedConfiguration:
    name: str
    figures: dict[str, Any]


def _block_follows_format(block: object) -> bool:
    """The shape the readable figure layout needs; a block that fails is refused, never partly shown."""
    if not isinstance(block, dict):
        return False
    interval = block.get("macro_f1_interval_95")
    if interval is not None and not (isinstance(interval, list) and len(interval) == 2):
        return False
    for key in ("bootstrap", "citations", "per_outcome", "confusion_matrix", "failures_by_expected"):
        if key in block and not isinstance(block[key], dict):
            return False
    citations = block.get("citations")
    if isinstance(citations, dict) and "counts" in citations:
        counts = citations["counts"]
        if not (isinstance(counts, dict) and {"cited_rules", "quotes", "expected_rules"} <= counts.keys()):
            return False
    if "bootstrap" in block and not {"method", "resamples", "seed"} <= block["bootstrap"].keys():
        return False
    if "per_outcome" in block and not all(isinstance(row, dict) for row in block["per_outcome"].values()):
        return False
    if "confusion_matrix" in block:
        matrix = block["confusion_matrix"]
        if not matrix or not all(isinstance(row, dict) and row for row in matrix.values()):
            return False
        if "failures_by_expected" in block and not set(matrix) <= set(block["failures_by_expected"]):
            return False
    return True


def load_published_summary(root: Path) -> tuple[Unit, list[PublishedConfiguration]]:
    """The unit state and, only when it is loaded, each configuration's recorded figures."""
    unit = Unit("engine_dev_published")
    metrics = read_json(unit, root / METRICS, METRICS)
    if unit.state != "loaded":
        return unit, []
    configurations = metrics.get("configurations") if isinstance(metrics, dict) else None
    if (not isinstance(metrics, dict) or metrics.get("split") != "dev" or not isinstance(configurations, dict)
            or not configurations or not all(_block_follows_format(b) for b in configurations.values())):
        unit.fail(METRICS, FORMAT_CHECK)
        return unit, []
    return unit, [PublishedConfiguration(name, {k: v for k, v in block.items() if k != "run_id"})
                  for name, block in sorted(configurations.items())]
