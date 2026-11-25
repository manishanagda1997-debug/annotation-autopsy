"""Helpers for the view model tests.

Every catalogue entry is approved (Q20 gate closed), so the view model is tested with the release catalogue.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from typing import Any

from annotation_autopsy.app.decision_summary import EMPTY_SUMMARY, DecisionSummary
from annotation_autopsy.app.import_result import ImportResult, import_result_from_dict
from annotation_autopsy.app.messages import CATALOGUE
from annotation_autopsy.app.viewmodel import Text
from annotation_autopsy.app.vm_screens import DossierView, build_dossier_view
from annotation_autopsy.report.constructed_samples import serialise
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes

CAT = CATALOGUE


def view_of(obj: dict[str, Any], summary: DecisionSummary = EMPTY_SUMMARY, **kwargs: Any) -> DossierView:
    result = validate_dossier_bytes(serialise(obj), **kwargs)
    assert result.ok, [i.message for i in result.issues]
    return build_dossier_view(result, summary, catalogue=CAT)


def texts(obj: Any) -> Iterator[Text]:
    """Every ``Text`` inside a view model record, in field order."""
    if isinstance(obj, Text):
        yield obj
    elif dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        for f in dataclasses.fields(obj):
            yield from texts(getattr(obj, f.name))
    elif isinstance(obj, (tuple, list)):
        for item in obj:
            yield from texts(item)


def all_strings(obj: Any) -> list[str]:
    return [t.value for t in texts(obj)]


def sample_import(**changes: Any) -> ImportResult:
    raw: dict[str, Any] = {
        "files": [
            {"role": "records", "name": "records.csv", "status": "read", "missing_fields": [], "rejected_columns": []},
            {"role": "sidecar", "name": "qc.csv", "status": "read", "missing_fields": ["reviewed_at"], "rejected_columns": []},
            {"role": "manifest", "name": "manifest.json", "status": "read", "missing_fields": [], "rejected_columns": []},
        ],
        "sidecar": {"status": "available", "reason_code": None},
        "guideline_versions": [{"requested_version": "1.0", "status": "found", "reason_code": None}],
        "submissions": [
            _sub("DEMO-T-001", "DEMO-A-001", "REJ", "rejected"),
            _sub("DEMO-T-002", "DEMO-A-002", "DISP", "disputed"),
            _sub("DEMO-T-003", "DEMO-A-003", "OK", "accepted"),
            _sub("DEMO-T-004", "DEMO-A-004", "PENDING", None),
            {**_sub("DEMO-T-005", None, "REJ", "rejected"), "qc_status": "ambiguous", "reason_code": "qc_join_ambiguous"},
        ],
        "unmapped_values": [{"value": "PENDING", "row_count": 1, "submissions": [{"task_id": "DEMO-T-004", "annotation_id": "DEMO-A-004"}]}],
        "join_counts": {"joined": 4, "ambiguous": 1, "no_matching_record": 0},
    }
    raw.update(changes)
    return import_result_from_dict(raw)


def _sub(task: str, annotation: str | None, value: str | None, decision_class: str | None) -> dict[str, Any]:
    return {
        "task_id": task,
        "annotation_id": annotation,
        "reviewer_decision": value,
        "decision_class": decision_class,
        "qc_status": "available",
        "reason_code": None,
        "reviewed_at": "2026-01-15T11:00:00Z",
        "guideline_version": "1.0",
    }
