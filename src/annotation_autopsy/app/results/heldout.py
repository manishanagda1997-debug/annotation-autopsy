"""Heldout_Page loader and view model (app-results Requirement 7).

Reads only ``results/engine/heldout_metrics.json`` and the two frozen held-out Run_Records in the configured
held-out record folder. Each Run_Record must be complete, carry the Run_ID the metrics name, the configuration hash of
``data/engine/configurations.json`` and the ``engine-v1`` commit given in the App configuration (the App runs no Git).
The view holds figures and counts only: no case ID, conversation, QC reason, Judgement or dossier ever enters it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.app.results.engine_dev import CONFIGURATIONS, configuration_hash
from annotation_autopsy.app.results.sources import Unit, inside, read_json

METRICS = "results/engine/heldout_metrics.json"
FIGURE_KEYS = ("cases", "engine_failures", "macro_f1", "macro_f1_interval_95", "per_outcome", "citations", "confusion_matrix",
               "failures_by_expected")


@dataclass
class HeldoutConfigurationView:
    name: str
    unit: Unit
    figures: dict[str, Any] = field(default_factory=dict)
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)


def _numbers_only(value: Any) -> Any:  # noqa: ANN401
    """Keep numbers, booleans, null and nested dicts or lists of them; drop every string (no case content)."""
    if isinstance(value, dict):
        return {str(k): _numbers_only(v) for k, v in value.items() if not isinstance(v, str)}
    if isinstance(value, list):
        return [_numbers_only(v) for v in value if not isinstance(v, str)]
    return value


def load_heldout(root: Path, record_folder: Path | None, engine_v1_commit: str | None) -> tuple[Unit, list[HeldoutConfigurationView]]:
    shared = Unit("heldout_metrics")
    metrics = read_json(shared, root / METRICS, METRICS)
    if shared.state != "loaded":
        return shared, []
    if not isinstance(metrics, dict) or not isinstance(metrics.get("configurations"), dict) or len(metrics["configurations"]) != 2:
        shared.fail(METRICS, "does not follow the held-out metrics format")
        return shared, []
    config_path = root / CONFIGURATIONS
    if not config_path.is_file():
        shared.missing.append(CONFIGURATIONS)
        return shared, []
    config_sha = configuration_hash(config_path.read_bytes())
    views = []
    for name, block in sorted(metrics["configurations"].items()):
        view = HeldoutConfigurationView(name, Unit(f"heldout_{name}"))
        unit = view.unit
        run_id = block.get("run_id") if isinstance(block, dict) else None
        if record_folder is None or engine_v1_commit is None:
            unit.missing.append("held-out record folder and engine-v1 commit")
        elif not isinstance(run_id, str) or not run_id or "/" in run_id or "\\" in run_id or run_id in (".", ".."):
            unit.fail(METRICS, f"no valid Run_ID for {name}")
        elif not inside(record_folder / run_id, record_folder):
            unit.fail("held-out record folder", "a run folder resolves outside the configured folder")
        else:
            label = f"held-out record folder/{name} run record"  # the Run_ID is not shown
            record = read_json(unit, record_folder / run_id / "run_record.json", label)
            if isinstance(record, dict):
                if record.get("complete") is not True:
                    unit.fail(label, "the run is not complete")
                if record.get("mode") != "heldout" or record.get("run_id") != run_id or record.get("configuration") != name:
                    unit.fail(label, "mode, Run_ID or configuration differs from the metrics file")
                if record.get("configuration_sha256") != config_sha:
                    unit.fail(label, "configuration hash differs from the configurations file")
                if record.get("commit") != engine_v1_commit:
                    unit.fail(label, "the run does not carry the engine-v1 commit")
        if unit.state == "loaded":
            view.figures = {k: _numbers_only(block[k]) for k in FIGURE_KEYS if k in block}
            view.groups = {k: _numbers_only(v) for k, v in (block.get("exercised_rule_split") or {}).items()}
        views.append(view)
    return shared, views
