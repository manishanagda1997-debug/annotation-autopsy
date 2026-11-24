"""Helpers for the decision file tests: put chosen decision samples into a temporary folder."""

from __future__ import annotations

import os
from pathlib import Path

from annotation_autopsy.app.decision_file import decision_file_name
from annotation_autopsy.app.provider import ProviderError
from annotation_autopsy.report.sample_fixtures import DECISIONS_BY_ID, dossier_bytes


def place(folder: Path, *sample_ids: str) -> dict[str, Path]:
    """Write the named decision samples into ``folder``. Returns sample ID to path."""
    folder.mkdir(parents=True, exist_ok=True)
    placed: dict[str, Path] = {}
    for sample_id in sample_ids:
        d = DECISIONS_BY_ID[sample_id]
        path = folder / decision_file_name(d.decision_id)
        path.write_bytes(d.content())
        placed[sample_id] = path
    return placed


def set_mtime(path: Path, seconds: float) -> None:
    os.utime(path, (seconds, seconds))


def snapshot(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(folder.iterdir()) if p.is_file()}


class BytesProvider:
    """A provider that returns given bytes per case key and counts its calls."""

    def __init__(self, by_key: dict[tuple[str, str | None], bytes]) -> None:
        self.by_key = dict(by_key)
        self.calls = 0

    def get_dossier(self, import_result: object, task_id: str, annotation_id: str | None) -> bytes:
        self.calls += 1
        try:
            return self.by_key[(task_id, annotation_id)]
        except KeyError:
            raise ProviderError("No dossier is available for this submission.") from None


def provider_for(*sample_ids: str) -> BytesProvider:
    import json

    by_key: dict[tuple[str, str | None], bytes] = {}
    for sample_id in sample_ids:
        data = dossier_bytes(sample_id)
        case = json.loads(data)["case"]
        by_key[(case["task_id"], case["annotation_id"])] = data
    return BytesProvider(by_key)
