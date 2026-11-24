"""The dossier provider: the single interface through which the app obtains a dossier (design 4).

The app never imports engine modules. Until the engine exists, ``SampleProvider`` returns the exact bytes
of a committed constructed sample. A provider never parses or validates; the caller hashes and validates
the bytes it receives. This module imports no UI library.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from annotation_autopsy.app.import_result import ImportResult

MANIFEST_NAME = "manifest.json"


class ProviderError(Exception):
    """The provider has no dossier for this submission, or could not read it. The message is plain language."""


class DossierProvider(Protocol):
    """One method: the exact bytes of the dossier for one submission."""

    def get_dossier(self, import_result: ImportResult, task_id: str, annotation_id: str | None) -> bytes: ...


class SampleProvider:
    """Returns the committed constructed sample whose case key matches. Reads only the bundle folder."""

    def __init__(self, root: Path) -> None:
        self._root = root
        manifest = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
        self._paths: dict[tuple[str, str | None], Path] = {}
        for entry in manifest["files"]:
            if entry["kind"] == "dossier":
                self._paths[(entry["task_id"], entry["annotation_id"])] = root / entry["path"]

    def get_dossier(self, import_result: ImportResult, task_id: str, annotation_id: str | None) -> bytes:
        path = self._paths.get((task_id, annotation_id))
        if path is None:
            raise ProviderError("No dossier is available for this submission.")
        try:
            return path.read_bytes()
        except OSError as error:
            raise ProviderError("The dossier file could not be read.") from error
