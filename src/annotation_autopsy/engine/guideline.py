"""Guideline clauses and the guideline manifest (Requirements 2.3 and 3.5).

A clause is the text of one rule from its number to the end of its paragraph, including its source tag, with its line
range and the SHA-256 of its exact text. Each item ``(a)`` to ``(d)`` of a rule's list is also a clause of its own
(``3.2(b)``), and the paragraph that opens section 8 is the clause ``section_8_introduction``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

SECTION_8_INTRODUCTION = "section_8_introduction"
RULE_START = re.compile(r"^([1-9])\.([0-9]{1,2}) ")
ITEM_START = re.compile(r"^- \(([a-d])\) ")
SOURCE_TAG = re.compile(r"\*\(([^)]*(?:\([^)]*\)[^)]*)*)\)\*\s*$")
MANIFEST_PATH = Path("data/engine/guideline_manifest.json")


class GuidelineError(ValueError):
    """A batch-level guideline failure: missing or unreadable manifest, or a file whose hash differs (Requirement 2.3)."""


@dataclass(frozen=True)
class Clause:
    clause_id: str
    text: str
    line_start: int
    line_end: int
    sha256: str
    source_tag: str | None


@dataclass(frozen=True)
class Guideline:
    version: str
    source_file: str
    sha256: str
    clauses: dict[str, Clause]

    def order(self) -> list[str]:
        """Clause IDs in the order they appear in the file."""
        return sorted(self.clauses, key=lambda c: (self.clauses[c].line_start, c))


def _clause(clause_id: str, lines: list[str], start: int, end: int) -> Clause:
    text = "\n".join(lines[start - 1:end])
    tag = SOURCE_TAG.search(lines[start - 1]) or SOURCE_TAG.search(text)
    return Clause(clause_id, text, start, end, hashlib.sha256(text.encode("utf-8")).hexdigest(), tag.group(1) if tag else None)


def parse_clauses(text: str) -> dict[str, Clause]:
    """Every numbered rule, every lettered item and the section 8 introduction of a guideline text."""
    lines = text.split("\n")
    clauses: dict[str, Clause] = {}
    in_section_8 = False
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("## "):
            in_section_8 = line.startswith("## 8.")
        start = index + 1
        end = start
        while end < len(lines) and lines[end].strip():
            end += 1
        match = RULE_START.match(line)
        if match:
            rule = f"{match.group(1)}.{match.group(2)}"
            clauses[rule] = _clause(rule, lines, start, end)
            for offset in range(start, end):
                item = ITEM_START.match(lines[offset])
                if item:
                    item_id = f"{rule}({item.group(1)})"
                    clauses[item_id] = _clause(item_id, lines, offset + 1, offset + 1)
            index = end
            continue
        if in_section_8 and line.strip() and not line.startswith("#") and SECTION_8_INTRODUCTION not in clauses:
            clauses[SECTION_8_INTRODUCTION] = _clause(SECTION_8_INTRODUCTION, lines, start, end)
            index = end
            continue
        index += 1
    return clauses


def load_manifest(root: Path) -> dict[str, dict[str, str]]:
    """The versions of the guideline manifest. A missing or malformed manifest is a batch-level failure."""
    try:
        data = json.loads((root / MANIFEST_PATH).read_text(encoding="utf-8"))
        versions = data["versions"]
        if data.get("kind") != "guideline_manifest" or not isinstance(versions, dict) or not versions:
            raise ValueError("malformed")
        for entry in versions.values():
            if set(entry) != {"path", "sha256"} or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
                raise ValueError("malformed entry")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise GuidelineError(f"guideline manifest {MANIFEST_PATH.as_posix()} is missing or malformed ({type(error).__name__})") from None
    return versions


def load_guideline(root: Path, manifest: dict[str, dict[str, str]], version: str) -> Guideline:
    """The guideline of a version that the manifest holds, after checking its bytes against the manifest hash."""
    entry = manifest[version]
    path = root / entry["path"]
    try:
        data = path.read_bytes()
    except OSError:
        raise GuidelineError(f"guideline file {entry['path']} cannot be read") from None
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry["sha256"] or b"\r" in data:
        raise GuidelineError(f"guideline file {entry['path']} differs from the manifest")
    return Guideline(version, entry["path"], digest, parse_clauses(data.decode("utf-8")))
