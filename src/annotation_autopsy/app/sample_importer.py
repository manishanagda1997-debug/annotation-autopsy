"""The stand-in importer until the product importer exists (its own spec).

``SampleImporter`` implements the ``Importer`` port. It ignores uploaded files and returns one committed,
constructed import result from the demonstration bundle, so the Import and Select screens work end to end
on fictional data. This module imports no UI library.
"""

from __future__ import annotations

import json
from pathlib import Path

from annotation_autopsy.app.import_result import ImportResult, import_result_from_dict


class SampleImporter:
    """Returns the import result stored in ``path`` (a ``*.import.json`` file of the bundle)."""

    accepts_files = False  # the Import screen shows no file inputs for this importer

    def __init__(self, path: Path) -> None:
        self.path = path

    def run(self, files: dict[str, bytes]) -> ImportResult:
        return import_result_from_dict(json.loads(self.path.read_text(encoding="utf-8")))
