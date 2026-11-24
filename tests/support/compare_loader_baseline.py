"""Compare two loader captures made by ``tests/support/capture_loader_baseline.py``, case by case.

Usage (from the repository root, with the project virtual environment):

    python tests/support/compare_loader_baseline.py <before folder> <after folder>

Each case (``synthetic/<name>`` and ``real/<dataset_id>``) is compared on its own. For every file under the case's
``out`` and ``attrs`` folders the helper prints one line: ``same``, ``missing`` (only before), ``extra`` (only after)
or ``different``. For a different file it prints the first differing line number (1-based) and byte offset
(0-based) and the two sizes. It never prints file content, because real outputs hold real text and worker IDs.

A case that is skipped or ended in an error in either capture is reported as ``NOT COMPARED`` and is never counted
as a successful comparison. A case whose input documents or fixture modules differ between the captures is reported
as ``INPUTS CHANGED`` (names only), because its outputs then say nothing about the loader.

Exit codes: 0 every case was compared and every file is the same; 1 any difference (a missing, extra or different
file, a missing case, a changed status or changed inputs); 2 no difference, but at least one case was not compared.
"""
from __future__ import annotations

import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFEST = "manifest.json"
OUTPUT_FOLDERS: tuple[str, ...] = ("out", "attrs")
BLOCK = 1 << 16
EXIT_SAME, EXIT_DIFFERENT, EXIT_NOT_COMPARED = 0, 1, 2


@dataclass(frozen=True)
class CaseResult:
    lines: tuple[str, ...]
    different: bool
    compared: bool


# ------------------------------------------------------------------ files


def output_files(case_dir: Path) -> dict[str, Path]:
    """Relative path (``out/...`` or ``attrs/...``) to file, for every file of a case."""
    found: dict[str, Path] = {}
    for folder in OUTPUT_FOLDERS:
        base = case_dir / folder
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                if path.is_file():
                    found[f"{folder}/{path.relative_to(base).as_posix()}"] = path
    return found


def _blocks(path: Path) -> Iterator[bytes]:
    with path.open("rb") as handle:
        yield from iter(lambda: handle.read(BLOCK), b"")


def first_difference(before: Path, after: Path) -> tuple[int, int] | None:
    """(1-based line number, 0-based byte offset) of the first differing byte, or None when the bytes are equal.

    When one file is a prefix of the other, the position is the end of the shorter file.
    """
    offset, line = 0, 1
    left, right = _blocks(before), _blocks(after)
    a, b = next(left, b""), next(right, b"")
    while a or b:
        size = min(len(a), len(b))
        equal = a[:size] == b[:size]  # fast path: only an unequal block is scanned byte by byte
        index = None if equal else next(i for i in range(size) if a[i] != b[i])
        if index is not None or size == 0:
            stop = index if index is not None else 0
            return line + a[:stop].count(b"\n"), offset + stop
        line += a[:size].count(b"\n")
        offset += size
        a, b = a[size:] or next(left, b""), b[size:] or next(right, b"")
    return None


def compare_file(name: str, before: Path | None, after: Path | None) -> tuple[str, bool]:
    """One report line for one file and whether it differs. The line holds no file content."""
    if after is None:
        return f"  missing    {name} (only in before)", True
    if before is None:
        return f"  extra      {name} (only in after)", True
    position = first_difference(before, after)
    if position is None:
        return f"  same       {name}", False
    line, offset = position
    sizes = f"sizes {before.stat().st_size} and {after.stat().st_size} bytes"
    return f"  different  {name}: first difference at line {line}, byte offset {offset}; {sizes}", True


# ------------------------------------------------------------------ cases


def load_manifest(folder: Path) -> dict[str, Any]:
    return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))["cases"]  # type: ignore[no-any-return]


def changed_inputs(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    names = sorted(set(before) | set(after))
    return [n for n in names if before.get(n) != after.get(n)]


def compare_files(before_dir: Path, after_dir: Path) -> tuple[list[str], bool]:
    left, right = output_files(before_dir), output_files(after_dir)
    lines: list[str] = []
    different = False
    for name in sorted(set(left) | set(right)):
        line, differs = compare_file(name, left.get(name), right.get(name))
        lines.append(line)
        different = different or differs
    if not left and not right:
        lines.append("  (no output files in either capture)")
        different = True
    return lines, different


def compare_case(name: str, before: Mapping[str, Any] | None, after: Mapping[str, Any] | None,
                 before_root: Path, after_root: Path) -> CaseResult:
    if before is None or after is None:
        side = "before" if before is None else "after"
        return CaseResult((f"{name}: DIFFERENT (case missing from the {side} capture)",), True, False)
    statuses = (before["status"], after["status"])
    if statuses != ("captured", "captured"):
        reasons = f"before: {before['status']} {before.get('reason') or ''}; after: {after['status']} {after.get('reason') or ''}"
        differs = statuses[0] != statuses[1]
        label = "DIFFERENT status, NOT COMPARED" if differs else "NOT COMPARED"
        return CaseResult((f"{name}: {label} ({reasons.strip()})",), differs, False)
    inputs = changed_inputs(before.get("inputs", {}), after.get("inputs", {}))
    lines, different = compare_files(before_root / name, after_root / name)
    head = [f"{name}: INPUTS CHANGED ({', '.join(inputs)})"] if inputs else []
    verdict = "DIFFERENT" if different or inputs else "SAME"
    return CaseResult((f"{name}: {verdict}", *head, *lines), different or bool(inputs), True)


def compare(before_root: Path, after_root: Path) -> tuple[list[str], int]:
    left, right = load_manifest(before_root), load_manifest(after_root)
    results = [compare_case(n, left.get(n), right.get(n), before_root, after_root) for n in sorted(set(left) | set(right))]
    lines = [line for r in results for line in r.lines]
    different = sum(r.different for r in results)
    not_compared = sum(not r.compared for r in results)
    lines.append(f"cases: {len(results)}, compared: {len(results) - not_compared}, not compared: {not_compared}, "
                 f"with a difference: {different}")
    if different:
        return lines, EXIT_DIFFERENT
    return lines, EXIT_NOT_COMPARED if not_compared else EXIT_SAME


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: compare_loader_baseline.py <before folder> <after folder>")
        return EXIT_DIFFERENT
    before_root, after_root = Path(args[0]), Path(args[1])
    for folder in (before_root, after_root):
        if not (folder / MANIFEST).is_file():
            print(f"refused: {folder} has no {MANIFEST}")
            return EXIT_DIFFERENT
    lines, code = compare(before_root, after_root)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
