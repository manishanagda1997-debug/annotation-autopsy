"""The Freeze_Record and the Evaluation_Record (Stage 5 task 5.11; design section 5, decisions P6, P10, P12 and P13).

The Freeze_Record (``data/pattern_analysis/freeze_record.json``) is written once, by
``scripts/freeze_patterns.py``, and never changed. The script names the items of design section 5; this
module adds every first-party module those code items import, directly or not, and fixes each item by the
SHA-256 of its bytes. Only file bytes are read: no value inside a data file is parsed.

Checking needs only the record: every recorded item must still exist with the same SHA-256, and no code file
may be added since the freeze (a new ``.py`` file in a frozen code folder, or a new first-party import of a
frozen file), nor a new T3 reference or development output.

The Evaluation_Record (``data/pattern_analysis/evaluation_record.jsonl``) is append-only. Each evaluation
step adds one line, ``{"outputs": {path: sha256}, "previous": sha256, "step": name}``, where ``previous`` is
the SHA-256 of the Freeze_Record bytes followed by the bytes of every earlier line. Editing, removing or
reordering an earlier line therefore breaks a later ``previous`` value. Removing the last lines leaves no
such trace, so each step's line is also committed to git as soon as it is written.

Every evaluation step calls ``check_evaluation_step`` first. It refuses with the name of each changed,
missing or added frozen item, each changed earlier output and each broken line.
"""

from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

FREEZE_RECORD = Path("data") / "pattern_analysis" / "freeze_record.json"
EVALUATION_RECORD = Path("data") / "pattern_analysis" / "evaluation_record.jsonl"
RECORD_VERSION = "freeze-v1"

CODE_FOLDERS: tuple[str, ...] = (
    "src/annotation_autopsy/activity",
    "src/annotation_autopsy/simulation",
    "src/annotation_autopsy/patterns",
)
# Every T3 reference file and development output that exists is frozen, not only the expected ones.
DATA_GLOBS: tuple[str, ...] = (
    "data/pattern_analysis/t3_reference_*.json",
    "data/simulated/generated/development/*",
)
# Any of these existing means evaluation has started: the freeze is refused (requirement 7.2).
EVALUATION_FILES: tuple[str, ...] = (
    "data/pattern_analysis/evaluation_record.jsonl",
    "data/pattern_analysis/predictions_evaluation.csv",
    "results/pattern_analysis/simulated_evaluation.json",
)
EVALUATION_GLOBS: tuple[str, ...] = (
    "results/pattern_analysis/real_*_evaluation.json",
    "data/simulated/generated/evaluation/*",
    "experiments/fairness_check/results/*",
    "data/processed/fairness_check/*",
)


class FreezeError(ValueError):
    """The freeze or an evaluation step is refused; the message names each item involved."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rel(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise FreezeError(f"{path} is outside the repository root") from error


# ---------------------------------------------------------------- first-party imports


def _module_files(root: Path, module: str) -> list[Path]:
    """The repository files that importing ``module`` runs: its package ``__init__`` files and itself."""
    parts = module.split(".")
    if parts[0] != "annotation_autopsy":
        script = root / "scripts" / f"{module}.py"
        return [script] if len(parts) == 1 and script.is_file() else []
    found: list[Path] = []
    for depth in range(1, len(parts) + 1):
        base = root / "src" / Path(*parts[:depth])
        for candidate in (base / "__init__.py", base.with_suffix(".py")):
            if candidate.is_file():
                found.append(candidate)
    return found


def _imported_modules(path: Path, root: Path) -> set[str]:
    tree = ast.parse(path.read_bytes(), filename=str(path))
    package: list[str] = []
    if path.is_relative_to(root / "src"):
        package = list(path.relative_to(root / "src").with_suffix("").parts)
        if path.name != "__init__.py":
            package = package[:-1]
        elif package:
            package = package[:-1]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - node.level + 1] if node.level > 1 else package
                module = ".".join([*base, *([node.module] if node.module else [])])
            else:
                module = node.module or ""
            if module:
                names.add(module)
                names |= {f"{module}.{alias.name}" for alias in node.names}
    return names


def import_closure(root: Path, start: Iterable[Path]) -> set[Path]:
    """``start`` and every first-party file they import, directly or not."""
    seen: set[Path] = set()
    todo = [p for p in start if p.is_file()]
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for module in _imported_modules(path, root):
            todo += [f for f in _module_files(root, module) if f not in seen]
    return seen


# ---------------------------------------------------------------- items


def _code_items(root: Path, start: Iterable[Path]) -> set[str]:
    """``start``, every ``.py`` file of the frozen code folders, and every first-party file they import."""
    files = [p for p in start if p.suffix == ".py"]
    for folder in CODE_FOLDERS:
        files += sorted((root / folder).rglob("*.py"))
    return {_rel(root, p) for p in import_closure(root, files)}


def _glob_items(root: Path) -> set[str]:
    return {_rel(root, p) for pattern in DATA_GLOBS for p in root.glob(pattern) if p.is_file()}


def expected_items(root: Path, required: Sequence[str]) -> tuple[list[str], list[str]]:
    """(every frozen item that exists, the missing ones): ``required``, their imports, the code folders and globs."""
    missing = sorted({name for name in required if not (root / name).is_file()})
    missing += sorted(f"{folder}/*.py" for folder in CODE_FOLDERS if not any((root / folder).rglob("*.py")))
    present = [name for name in required if (root / name).is_file()]
    items = set(present) | _code_items(root, [root / name for name in present]) | _glob_items(root)
    return sorted(items), missing


def evaluation_outputs(root: Path) -> list[str]:
    """Every evaluation output that already exists."""
    found = [name for name in EVALUATION_FILES if (root / name).exists()]
    for pattern in EVALUATION_GLOBS:
        found += [_rel(root, p) for p in root.glob(pattern)]
    return sorted(found)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def create_freeze_record(root: Path, required: Sequence[str]) -> Path:
    """Write the Freeze_Record once. Refused if it exists, if evaluation has started, or if an item is missing."""
    path = root / FREEZE_RECORD
    if path.exists():
        raise FreezeError(f"{FREEZE_RECORD.as_posix()} already exists and is never overwritten")
    started = evaluation_outputs(root)
    if started:
        raise FreezeError("evaluation outputs already exist, so the freeze is refused: " + ", ".join(started))
    items, missing = expected_items(root, required)
    if missing:
        raise FreezeError("frozen items are missing: " + ", ".join(missing))
    record = {"record_version": RECORD_VERSION, "hash": "sha256", "items": {name: sha256_file(root / name) for name in items}}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(_canonical(record))
    return path


def read_freeze_record(root: Path) -> dict[str, str]:
    path = root / FREEZE_RECORD
    if not path.is_file():
        raise FreezeError(f"no freeze record: {FREEZE_RECORD.as_posix()} does not exist, so evaluation is refused")
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FreezeError(f"{FREEZE_RECORD.as_posix()} is not valid JSON: {error}") from error
    if not isinstance(record, dict):
        raise FreezeError(f"{FREEZE_RECORD.as_posix()} is not a {RECORD_VERSION} record")
    items = record.get("items")
    if record.get("record_version") != RECORD_VERSION or record.get("hash") != "sha256" or not isinstance(items, dict) or not items:
        raise FreezeError(f"{FREEZE_RECORD.as_posix()} is not a {RECORD_VERSION} record")
    return {str(k): str(v) for k, v in items.items()}


def freeze_problems(root: Path) -> list[str]:
    """Each frozen item that changed, went missing or was added since the freeze, by name."""
    recorded = read_freeze_record(root)
    present = [name for name in recorded if (root / name).is_file()]
    problems = [f"missing: {name}" for name in recorded if name not in present]
    problems += [f"changed: {name}" for name in present if sha256_file(root / name) != recorded[name]]
    current = _code_items(root, [root / name for name in present]) | _glob_items(root)
    problems += [f"added since the freeze: {name}" for name in current - set(recorded)]
    return sorted(set(problems))


# ---------------------------------------------------------------- Evaluation_Record


def _lines(root: Path) -> list[str]:
    path = root / EVALUATION_RECORD
    if not path.exists():
        return []
    text = path.read_bytes().decode("utf-8")
    if text and not text.endswith("\n"):
        raise FreezeError(f"{EVALUATION_RECORD.as_posix()}: the last line is incomplete")
    return text.splitlines(keepends=True)


def _previous(root: Path, earlier: Sequence[str]) -> str:
    """SHA-256 of the Freeze_Record bytes followed by the bytes of every earlier line."""
    digest = hashlib.sha256((root / FREEZE_RECORD).read_bytes())
    for line in earlier:
        digest.update(line.encode("utf-8"))
    return digest.hexdigest()


def read_evaluation_record(root: Path) -> list[dict[str, object]]:
    lines: list[dict[str, object]] = []
    for number, line in enumerate(_lines(root), start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as error:
            raise FreezeError(f"{EVALUATION_RECORD.as_posix()} line {number} is not valid JSON") from error
        if (not isinstance(entry, dict) or set(entry) != {"step", "outputs", "previous"} or not isinstance(entry["step"], str)
                or not isinstance(entry["outputs"], dict) or not entry["outputs"] or not isinstance(entry["previous"], str)):
            raise FreezeError(f"{EVALUATION_RECORD.as_posix()} line {number} is not a step line")
        lines.append(entry)
    return lines


def evaluation_record_problems(root: Path) -> list[str]:
    """Each broken line and each earlier output that no longer matches its line, by line and path."""
    problems: list[str] = []
    raw = _lines(root)
    for number, entry in enumerate(read_evaluation_record(root), start=1):
        if entry["previous"] != _previous(root, raw[: number - 1]):
            problems.append(f"evaluation record line {number} ({entry['step']}): an earlier line or the freeze record was edited, removed or reordered")
        outputs = entry["outputs"]
        assert isinstance(outputs, dict)
        for name, digest in sorted(outputs.items()):
            path = root / name
            if not path.is_file():
                problems.append(f"evaluation record line {number} ({entry['step']}): missing: {name}")
            elif sha256_file(path) != digest:
                problems.append(f"evaluation record line {number} ({entry['step']}): changed: {name}")
    return problems


def check_evaluation_step(root: Path) -> None:
    """Run first by every evaluation step: the Freeze_Record and every earlier Evaluation_Record line."""
    problems = freeze_problems(root) + evaluation_record_problems(root)
    if problems:
        raise FreezeError("refused, the frozen state no longer holds: " + "; ".join(problems))


def append_evaluation_line(root: Path, step: str, outputs: Sequence[Path]) -> Mapping[str, object]:
    """Append one line for ``step`` holding the path and SHA-256 of each output. A step is recorded once."""
    if not step or not outputs:
        raise FreezeError("an evaluation line needs a step name and at least one output")
    check_evaluation_step(root)
    if any(entry["step"] == step for entry in read_evaluation_record(root)):
        raise FreezeError(f"the evaluation step {step!r} is already in {EVALUATION_RECORD.as_posix()}")
    entry = {"outputs": {_rel(root, p): sha256_file(p) for p in outputs}, "previous": _previous(root, _lines(root)), "step": step}
    path = root / EVALUATION_RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")
    return entry
