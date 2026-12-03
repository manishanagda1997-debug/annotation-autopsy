"""Watch_Report_Page loader and view model (app-results Requirement 3).

Reads ``results/watch_report/manifest.json`` first, then only the files it lists. Each listed file's SHA-256 and
provenance must match the manifest; the report and the constructed observations must validate with the Stage 6
formats; no constructed reference may equal a simulated annotator reference or appear in a simulated flag. The view
holds only Stage 6 records and fixed Stage 6 text; this module has no detector, percentile, focus or AI-domain logic.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.app.results.sources import Unit, read_json, sha256_file
from annotation_autopsy.watch.formats import ConstructedObservations, FormatError, WatchReport, validate_record

FOLDER = "results/watch_report"
EXPECTED = {"watch_report.json": "constructed_demonstration", "readable_summary.md": "constructed_demonstration",
            "constructed_observations.json": "constructed_example", "manifest.json": None}


@dataclass(frozen=True)
class WatchView:
    report: WatchReport
    observations: ConstructedObservations
    by_signal: "OrderedDict[str, list]"  # signal code -> flags, in report order


def load_watch(root: Path) -> tuple[Unit, WatchView | None]:
    unit = Unit("watch")
    folder = root / FOLDER
    manifest = read_json(unit, folder / "manifest.json", f"{FOLDER}/manifest.json")
    if unit.state != "loaded":
        return unit, None
    try:
        validate_record(manifest)
    except FormatError as error:
        unit.fail(f"{FOLDER}/manifest.json", "format: " + "; ".join(error.issues))
        return unit, None
    listed = {f["name"]: f for f in manifest["files"]}
    for name, provenance in EXPECTED.items():
        if name == "manifest.json":
            continue
        entry = listed.get(name)
        path = folder / name
        if entry is None:
            unit.fail(f"{FOLDER}/manifest.json", f"does not list {name}")
        elif not path.is_file():
            unit.missing.append(f"{FOLDER}/{name}")
        else:
            if sha256_file(path) != entry["sha256"]:
                unit.fail(f"{FOLDER}/{name}", "SHA-256 differs from the manifest")
            if entry["provenance"] != provenance:
                unit.fail(f"{FOLDER}/{name}", "provenance differs from the expected label")
    if unit.state != "loaded":
        return unit, None
    try:
        report = validate_record(json.loads((folder / "watch_report.json").read_text(encoding="utf-8")))
        observations = validate_record(json.loads((folder / "constructed_observations.json").read_text(encoding="utf-8")))
    except FormatError as error:
        unit.fail(f"{FOLDER}/{error.format_id}", "format: " + "; ".join(error.issues))
        return unit, None
    except (OSError, ValueError):
        unit.fail(FOLDER, "unreadable or not JSON")
        return unit, None
    simulated = {e.annotator_ref for e in report.annotator_reports} | {f.flag_ref for e in report.annotator_reports for f in e.flags}
    constructed = {o.observation_ref for o in observations.observations} | {o.evidence_ref for o in observations.observations}
    if simulated & constructed:
        unit.fail(f"{FOLDER}/constructed_observations.json", "a constructed reference is linked to a simulated annotator")
        return unit, None
    by_signal: OrderedDict[str, list] = OrderedDict()
    for entry in report.annotator_reports:
        for flag in entry.flags:
            by_signal.setdefault(flag.signal_code or "model_match", []).append(flag)
    return unit, WatchView(report, observations, OrderedDict(sorted(by_signal.items())))
