"""Read-only source loading for the Stage 11 results pages (app-results design sections 2 and 5).

Every loader returns a ``SourceState``: ``pending`` when a required file or folder is absent, ``error`` when a file
exists but fails a check, ``loaded`` otherwise. All checks of a Validation_Unit run and every failure is collected;
an error takes precedence over pending, so the state never depends on the order of the checks. Errors name the file
(repository-relative, or a folder label for folders outside the repository) and the check, never file content.
Nothing here writes a file or uses the network.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

State = Literal["pending", "error", "loaded"]


@dataclass(frozen=True)
class Failure:
    file: str
    check: str


@dataclass
class Unit:
    """One Validation_Unit: collects missing files and failed checks, then decides its state."""

    name: str
    missing: list[str] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)

    def fail(self, file: str, check: str) -> None:
        self.failures.append(Failure(file, check))

    @property
    def state(self) -> State:
        if self.failures:
            return "error"
        return "pending" if self.missing else "loaded"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(unit: Unit, path: Path, label: str) -> Any | None:  # noqa: ANN401
    """Parse a JSON file into the unit; record a missing file or a failed parse. Returns None when not usable."""
    if not path.is_file():
        unit.missing.append(label)
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        unit.fail(label, "unreadable or not JSON")
        return None


def inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False
