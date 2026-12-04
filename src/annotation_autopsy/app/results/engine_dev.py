"""Engine_Dev_Page loader and view model (app-results Requirement 5).

Validation_Units: the shared dev metrics file ``results/engine/dev_metrics.json``; and, per configuration named in it,
that configuration's Run_Record folder (``<record folder>/<Run_ID>/``), its per-case records and its dossiers
(``<output folder>/<Run_ID>/``). A configuration's Run_Record must be complete, carry the Run_ID the metrics name,
the current configuration hash and the SHA-256 of ``benchmark/dev/case_input.json``. Spans come from the final
answered call record of a case and are shown only when their offsets and text match the case input exactly. The page
shows the QC reason and span texts, never a whole conversation and never a rater or worker ID.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.app.results.sources import Unit, inside, read_json, sha256_file

METRICS = "results/engine/dev_metrics.json"
CASE_INPUT = "benchmark/dev/case_input.json"
CONFIGURATIONS = "data/engine/configurations.json"


@dataclass(frozen=True)
class Span:
    source: str
    text: str
    matched: bool


@dataclass(frozen=True)
class CaseView:
    case_id: str
    path: str
    outcome: str
    outcome_basis: str
    engine_failure: bool
    failed_checks: list[str]
    deciding_rules: list[str]
    quotes: list[dict[str, str]]
    qc_reason: str | None
    spans: list[Span] | None  # None: no answered call record for this case


@dataclass
class ConfigurationView:
    name: str
    unit: Unit
    run_id: str | None = None
    figures: dict[str, Any] = field(default_factory=dict)
    cases: dict[str, CaseView] = field(default_factory=dict)  # validated case index: case ID -> view


def configuration_hash(raw: bytes) -> str:
    data = json.loads(raw.decode("utf-8"))
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def _final_answer(calls: Path, case_key: str) -> dict[str, Any] | None:
    """The answer of the last answered call of a case (highest judgement then transport attempt)."""
    safe = case_key.replace("/", "_")
    best: tuple[int, int, dict[str, Any]] | None = None
    for path in calls.glob(f"{safe}-j*-t*.json") if calls.is_dir() else []:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            answer = json.loads(record["answer_text"]) if record.get("answer_text") else None
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(answer, dict):
            key = (int(record.get("judgement_attempt", 0)), int(record.get("transport_attempt", 0)))
            if best is None or key > best[:2]:
                best = (*key, answer)
    return best[2] if best else None


def _spans(answer: dict[str, Any] | None, case: dict[str, Any]) -> list[Span] | None:
    if answer is None:
        return None
    out = []
    for source, field_name in (("bot_response", "response_spans"), ("conversation_context", "conversation_spans")):
        for span in answer.get(field_name, []) or []:
            if not isinstance(span, dict):
                continue
            text, start, end = str(span.get("text", "")), span.get("start"), span.get("end")
            original = case.get(source) or ""
            matched = isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(original) and original[start:end] == text
            out.append(Span(source, text, matched))
    return out


def load_engine_dev(root: Path, record_folder: Path | None, output_folder: Path | None) -> tuple[Unit, list[ConfigurationView]]:
    shared = Unit("engine_dev_metrics")
    metrics = read_json(shared, root / METRICS, METRICS)
    if shared.state != "loaded" or not isinstance(metrics, dict) or not isinstance(metrics.get("configurations"), dict):
        if shared.state == "loaded":
            shared.fail(METRICS, "does not follow the metrics format")
        return shared, []
    case_input = read_json(shared, root / CASE_INPUT, CASE_INPUT)
    config_raw = (root / CONFIGURATIONS).read_bytes() if (root / CONFIGURATIONS).is_file() else None
    if config_raw is None:
        shared.missing.append(CONFIGURATIONS)
    if shared.state != "loaded":
        return shared, []
    cases_by_id = {c["case_id"]: c for c in case_input.get("cases", []) if isinstance(c, dict) and "case_id" in c}
    input_sha, config_sha = sha256_file(root / CASE_INPUT), configuration_hash(config_raw)
    views = []
    for name, block in sorted(metrics["configurations"].items()):
        view = ConfigurationView(name, Unit(f"engine_dev_{name}"))
        unit = view.unit
        run_id = block.get("run_id") if isinstance(block, dict) else None
        if record_folder is None or output_folder is None:
            unit.missing.append("engine dev record and output folders")
            views.append(view)
            continue
        if not isinstance(run_id, str) or "/" in run_id or "\\" in run_id or run_id in ("", ".", ".."):
            unit.fail(METRICS, f"no valid Run_ID for {name}")
            views.append(view)
            continue
        run_dir, out_dir = record_folder / run_id, output_folder / run_id
        if not inside(run_dir, record_folder) or not inside(out_dir, output_folder):
            unit.fail("engine dev folders", "a run folder resolves outside its configured folder")
            views.append(view)
            continue
        label = f"record folder/{run_id}/run_record.json"
        record = read_json(unit, run_dir / "run_record.json", label)
        if isinstance(record, dict):
            if record.get("complete") is not True:
                unit.fail(label, "the run is not complete")
            if record.get("run_id") != run_id or record.get("configuration") != name:
                unit.fail(label, "Run_ID or configuration differs from the metrics file")
            if record.get("configuration_sha256") != config_sha:
                unit.fail(label, "configuration hash differs from the configurations file")
            if record.get("input_sha256") != input_sha:
                unit.fail(label, "input SHA-256 differs from the dev case input")
        if unit.state == "loaded" and isinstance(record, dict):
            for case_key in record.get("case_ids", []):
                safe = str(case_key).replace("/", "_")
                case_path, dossier_path = run_dir / "cases" / f"{safe}.json", out_dir / f"{safe}.dossier.json"
                if not (inside(case_path, run_dir) and inside(dossier_path, out_dir)):
                    unit.fail("engine dev folders", "a case file resolves outside its run folder")
                    continue
                case = read_json(unit, case_path, f"record folder/{run_id}/cases/{safe}.json")
                if not dossier_path.is_file():
                    unit.missing.append(f"output folder/{run_id}/{safe}.dossier.json")
                if not isinstance(case, dict):
                    continue
                source = cases_by_id.get(case_key, {})
                view.cases[str(case_key)] = CaseView(
                    case_id=str(case_key), path=str(case.get("path", "")), outcome=str(case.get("outcome", "")),
                    outcome_basis=str(case.get("outcome_basis", "")), engine_failure=bool(case.get("engine_failure")),
                    failed_checks=[c for attempt in case.get("failed_checks", []) for c in attempt],
                    deciding_rules=list(case.get("deciding_clauses", [])), quotes=list(case.get("quotes", [])),
                    qc_reason=source.get("qc_reason"), spans=_spans(_final_answer(run_dir / "calls", str(case_key)), source))
        if unit.state == "loaded":
            view.run_id = run_id
            view.figures = {k: v for k, v in block.items() if k != "run_id"}
        else:
            view.cases = {}  # a failed or pending configuration shows no figure and no case
        views.append(view)
    return shared, views


def scoring_amendment(root: Path, metrics_file: str = METRICS) -> dict[str, str] | None:
    """The ``scoring_amendment`` of a metrics file, copied as recorded, or None when it is absent or malformed."""
    unit = Unit("scoring_amendment")
    metrics = read_json(unit, root / metrics_file, metrics_file)
    block = metrics.get("scoring_amendment") if isinstance(metrics, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get("date"), str) or not isinstance(block.get("protocol_heading"), str):
        return None
    heading = block["protocol_heading"]
    prefix = block["date"] + ": "
    return {"date": block["date"], "summary": heading[len(prefix):] if heading.startswith(prefix) else heading}
