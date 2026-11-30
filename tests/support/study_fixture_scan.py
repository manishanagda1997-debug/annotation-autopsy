"""Literal collection for the fixture and test-data hygiene checks (study task 22.6; R14.3, R14.6).

String literals are read from the syntax tree, never from comments. A literal is skipped by
structure, not by guess: operands inside an ``assert``, the ``match=`` and ``reason=`` arguments,
arguments of ``pytest.fail`` and ``pytest.skip``, docstrings, dictionary keys and keyword names,
and any literal without whitespace (rule names, file names, column names and identifiers). The
static parts of f-strings are literals of their own; multi-line literals are read whole.

For the raw comparison, a literal is trimmed of the whitespace at its ends before the length
threshold applies, and the trimmed text is compared: ``" annotation "`` is ten characters and is
not compared, while a single word of twelve or more characters with padding is.

A fixture text value is marked as invented when it starts with the word ``synthetic`` in any
letter case, followed by a character that is not a letter (``-``, ``_``, a space, a comma) or by
the end of the text. ``SYNTHETIC_PREFIX`` is the
form the builders in ``study_synthetic.py`` write; the other letter cases and the space form keep
the case and spacing tests of the loaders possible (for example ``SYNTHETIC REFERENCE 1`` or
``Synthetic sentence one``). Only the leading part of an f-string sets the mark: either a fixed
part that is marked, or a plain ``{NAME}`` (no conversion, no format) where ``NAME`` is bound once,
at module level, to a marked literal and assigned nowhere else in the module (for example
``f"{RESPONSE_SENTINEL} one for {domain}"``). The later fixed parts of such an f-string belong to
the marked value. A fixture value that is an identifier padded with spaces (no whitespace inside
the trimmed text) is not a text value for the mark rule; the other checks still read it.

"Bound exactly once" counts every binding form anywhere in the module, so a name that any scope
could shadow is never accepted: assignment and deletion targets (including ``for``, ``with``,
comprehension and ``:=`` targets), function parameters of every kind, ``import`` and ``from ...
import`` names, ``def`` and ``class`` names, ``except ... as`` names, ``match`` capture names, type
parameters, and ``global`` or ``nonlocal`` declarations. A module that calls ``globals``,
``locals``, ``vars``, ``exec``, ``eval``, ``setattr`` or ``__import__`` could rebind a name at run
time, and a module with a ``from ... import *`` may bind any name, so no name of such a module is
accepted. This is a conservative static check, not a guarantee: a change made to the module's
namespace from outside it (another module setting an attribute on it, or an edit through
``sys.modules``) is not seen.
"""
from __future__ import annotations

import ast
import csv
import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

SYNTHETIC_PREFIX = "synthetic-"
MARK_WORD = "synthetic"
REBINDING_CALLS = ("globals", "locals", "vars", "exec", "eval", "setattr", "__import__")
SKIPPED_CALLS = ("pytest.fail", "pytest.skip")
SKIPPED_KEYWORDS = ("match", "reason")
ANCHOR_LENGTH = 12
CHUNK_CHARACTERS = 1 << 20
CSV_DELIMITERS = {".csv": ",", ".tsv": "\t"}
# Decoded values (CSV cells, JSON strings, Parquet cells) are joined with a NUL character, which no test
# literal holds, so a match can never run from one value into the next.
CELL_SEPARATOR = "\x00"


def scan_files(root: Path) -> list[Path]:
    """Every study test file, study test helper, study support helper and study fixture, found by glob."""
    found = {*root.glob("tests/study/*.py"), *root.glob("tests/support/study_*.py"), *root.glob("tests/fixtures/study_*.py")}
    return sorted(found)


def fixture_files(root: Path) -> list[Path]:
    return sorted(root.glob("tests/fixtures/study_*.py"))


def is_marked(text: str) -> bool:
    """True when ``text`` starts with ``synthetic`` in any letter case and the next character, if any,
    is not a letter in any script (``str.isalpha``), so ``synthetic-`` and ``SYNTHETIC REF`` are
    marked and ``synthetics`` or ``syntheticé`` are not."""
    size = len(MARK_WORD)
    return text[:size].lower() == MARK_WORD and (len(text) == size or not text[size].isalpha())


def _skipped(tree: ast.AST) -> set[int]:
    skipped: set[int] = set()

    def skip_all(node: ast.AST) -> None:
        skipped.update(id(n) for n in ast.walk(node))

    for node in ast.walk(tree):
        if isinstance(node, ast.Assert):
            skip_all(node)
        elif isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skipped.add(id(first.value))
        elif isinstance(node, ast.Call):
            if ast.unparse(node.func) in SKIPPED_CALLS:
                skip_all(node)
            for keyword in node.keywords:
                if keyword.arg in SKIPPED_KEYWORDS:
                    skip_all(keyword.value)
        elif isinstance(node, ast.Dict):
            for key in node.keys:
                if key is not None:
                    skip_all(key)
    return skipped


def _bound_names(node: ast.AST) -> list[str]:
    """The names that one syntax node binds, in any binding form."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return [node.id]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [alias.asname or alias.name.split(".")[0] for alias in node.names]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Global, ast.Nonlocal)):
        return list(node.names)
    if isinstance(node, ast.ExceptHandler) and node.name:
        return [node.name]
    if isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
        return [node.name]
    if isinstance(node, ast.MatchMapping) and node.rest:
        return [node.rest]
    type_param_kinds = tuple(getattr(ast, kind) for kind in ("TypeVar", "ParamSpec", "TypeVarTuple") if hasattr(ast, kind))
    if type_param_kinds and isinstance(node, type_param_kinds):
        return [node.name]  # type: ignore[attr-defined]
    return []


def _binding_counts(tree: ast.Module) -> dict[str, int]:
    """How often each name is bound anywhere in the module, in every scope and every binding form."""
    counts: dict[str, int] = {}
    for node in ast.walk(tree):
        for name in _bound_names(node):
            counts[name] = counts.get(name, 0) + 1
    return counts


def _may_rebind_unseen(tree: ast.Module) -> bool:
    """True when the module may bind a name the counter cannot see: a wildcard import or a rebinding call."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in REBINDING_CALLS:
            return True
    return False


def _marked_names(tree: ast.Module) -> set[str]:
    """Names bound exactly once in the whole module, by a module-level statement, to a marked string literal."""
    if _may_rebind_unseen(tree):
        return set()
    counts = _binding_counts(tree)
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            target, value = node.target, node.value
        else:
            continue
        if isinstance(target, ast.Name) and isinstance(value, ast.Constant) and isinstance(value.value, str):
            if is_marked(value.value) and counts.get(target.id) == 1:
                names.add(target.id)
    return names


def _first_part_marked(first: ast.expr, names: set[str]) -> bool:
    if isinstance(first, ast.Constant):
        return isinstance(first.value, str) and is_marked(first.value)
    return (
        isinstance(first, ast.FormattedValue)
        and first.conversion == -1
        and first.format_spec is None
        and isinstance(first.value, ast.Name)
        and first.value.id in names
    )


def _marked_tails(tree: ast.Module) -> set[int]:
    """Static parts of f-strings whose first part is marked."""
    names = _marked_names(tree)
    tails: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) and node.values and _first_part_marked(node.values[0], names):
            tails.update(id(part) for part in node.values[1:])
    return tails


def _string_constants(tree: ast.AST, skipped: set[int]) -> Iterator[ast.Constant]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skipped:
            if re.search(r"\s", node.value):
                yield node


def string_values(source: str) -> list[str]:
    """Every string literal of ``source``, none skipped: the input of the worker-ID, email and marker checks."""
    return [node.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Constant) and isinstance(node.value, str)]


def literals(source: str) -> list[str]:
    """The string literals of ``source`` that are not skipped by structure and contain whitespace."""
    tree = ast.parse(source)
    return [node.value for node in _string_constants(tree, _skipped(tree))]


def unmarked_texts(source: str, min_length: int) -> list[str]:
    """Fixture text values of at least ``min_length`` characters that do not carry the synthetic mark."""
    tree = ast.parse(source)
    skipped = _skipped(tree) | _marked_tails(tree)
    return [
        node.value
        for node in _string_constants(tree, skipped)
        if len(node.value) >= min_length and re.search(r"\s", node.value.strip()) and not is_marked(node.value)
    ]


def long_literals(files: Iterable[Path], min_length: int) -> dict[str, set[str]]:
    """Every literal of at least ``min_length`` characters once trimmed, as trimmed text, with the files that hold it.

    A literal that holds ``CELL_SEPARATOR`` (for example a NUL-separated ``git status -z`` output in a
    test) is split at it, and each piece with whitespace is a searched text of its own, so no searched
    text ever holds the separator that keeps decoded values apart.
    """
    found: dict[str, set[str]] = {}
    for path in files:
        for text in literals(path.read_text(encoding="utf-8")):
            for piece in text.split(CELL_SEPARATOR):
                trimmed = piece.strip()
                if len(trimmed) >= min_length and re.search(r"\s", piece):
                    found.setdefault(trimmed, set()).add(path.name)
    return found


def trie_pattern(words: Iterable[str]) -> re.Pattern[str]:
    """One regular expression that matches any of ``words``, built as a character trie for speed."""
    trie: dict = {}
    for word in words:
        node = trie
        for char in word:
            node = node.setdefault(char, {})
        node[""] = {}

    def build(node: dict) -> str:
        ends = "" in node
        branches = [re.escape(char) + build(child) for char, child in sorted(node.items()) if char != ""]
        if not branches:
            return ""
        body = branches[0] if len(branches) == 1 and not ends else "(?:" + "|".join(branches) + ")"
        return body + ("?" if ends and branches else "")

    return re.compile(build(trie) or r"(?!x)x")


class TextFinder:
    """Finds which of ``wanted`` (each at least ``ANCHOR_LENGTH`` long) occur in a text.

    A trie of the first ``ANCHOR_LENGTH`` characters, inside a lookahead, finds every candidate
    position in one pass, overlapping candidates included; each candidate is then compared in full.
    """

    def __init__(self, wanted: Iterable[str]) -> None:
        self.by_anchor: dict[str, list[str]] = {}
        for word in wanted:
            if len(word) < ANCHOR_LENGTH:
                raise ValueError(f"a searched text is shorter than {ANCHOR_LENGTH} characters")
            self.by_anchor.setdefault(word[:ANCHOR_LENGTH], []).append(word)
        self.longest = max((len(w) for words in self.by_anchor.values() for w in words), default=ANCHOR_LENGTH)
        # A lookahead, so that anchors that overlap in the text are all found.
        self.pattern = re.compile("(?=(" + trie_pattern(self.by_anchor).pattern + "))")

    def find(self, text: str) -> set[str]:
        found: set[str] = set()
        for match in self.pattern.finditer(text):
            for word in self.by_anchor[match.group(1)]:
                if text.startswith(word, match.start()):
                    found.add(word)
        return found


def _json_strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from _json_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_strings(item)


def _file_chunks(path: Path, overlap: int) -> Iterator[str]:
    tail = ""
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        while chunk := handle.read(CHUNK_CHARACTERS):
            yield tail + chunk
            tail = (tail + chunk)[-overlap:] if overlap else ""


def _jsonl_values(path: Path) -> Iterator[str]:
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                yield CELL_SEPARATOR.join(_json_strings(json.loads(line)))
            except ValueError:
                continue


def _json_values(path: Path) -> Iterator[str]:
    try:
        yield CELL_SEPARATOR.join(_json_strings(json.loads(path.read_text(encoding="utf-8", errors="replace"))))
    except ValueError:
        return


def _csv_values(path: Path, delimiter: str) -> Iterator[str]:
    """Decoded cell values of a CSV or TSV file (doubled quotes undone, quoted line breaks kept), one per joined piece.

    A chunk ends only after a whole cell, so no cell is ever cut at a chunk boundary and no overlap is needed.
    """
    csv.field_size_limit(sys.maxsize)
    cells: list[str] = []
    size = 0
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        for row in csv.reader(handle, delimiter=delimiter):
            cells.extend(row)
            size += sum(len(cell) for cell in row)
            if size >= CHUNK_CHARACTERS:
                yield CELL_SEPARATOR.join(cells)
                cells, size = [], 0
    if cells:
        yield CELL_SEPARATOR.join(cells)


def _parquet_values(path: Path) -> Iterator[str]:
    """Cell text of a Parquet file through the project's only Parquet reader, one cell per joined piece.

    ``read_parquet_records`` returns every non-null cell as ``str`` (its converters turn numbers, booleans,
    dates and times into text, and it refuses a column type it cannot convert). A chunk ends only after a
    whole cell, so no cell is ever cut at a chunk boundary and no overlap is needed.
    """
    from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records

    cells: list[str] = []
    size = 0
    for row in read_parquet_records(path, read_parquet_header(path)):
        for cell in row:
            if cell is not None:
                cells.append(cell)
                size += len(cell)
        if size >= CHUNK_CHARACTERS:
            yield CELL_SEPARATOR.join(cells)
            cells, size = [], 0
    if cells:
        yield CELL_SEPARATOR.join(cells)


def raw_texts(path: Path, overlap: int) -> Iterator[str]:
    """The decoded text of one raw file, streamed in pieces that overlap by ``overlap`` characters.

    Text files are read as text. CSV and TSV files are read as text and also as their decoded cell
    values, so a quote stored doubled inside a quoted cell is compared as one quote. JSON and JSON
    lines files are read as text and also as their decoded string values, so escaped quotes, line
    breaks and ``\\u`` escapes are compared unescaped. A Parquet file is read as the text of its
    cells through ``annotation_autopsy.ingest.study.parquet``, one cell per line.
    """
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        yield from _parquet_values(path)
        return
    yield from _file_chunks(path, overlap)
    if suffix in CSV_DELIMITERS:
        yield from _csv_values(path, CSV_DELIMITERS[suffix])
    elif suffix == ".jsonl":
        yield from _jsonl_values(path)
    elif suffix == ".json":
        yield from _json_values(path)


def found_in_raw(folder: Path, finder: TextFinder) -> dict[str, set[str]]:
    """Each searched text found in a file under ``folder``, with the raw files that hold it."""
    found: dict[str, set[str]] = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        for piece in raw_texts(path, finder.longest - 1):
            for word in finder.find(piece):
                found.setdefault(word, set()).add(path.relative_to(folder).as_posix())
    return found


def fixture_dataset(root: Path, path: Path) -> str | None:
    """The Dataset_ID of a fixture named ``study_<id>.py`` when ``data/study_datasets/<id>/`` exists, else None."""
    name = path.stem.removeprefix("study_")
    return name if (root / "data" / "study_datasets" / name / "field_mapping.md").is_file() else None


def documented_missing_codes(root: Path, dataset_ids: Iterable[str] | None = None) -> set[str]:
    """The text missing codes documented in the committed Field_Mapping of each dataset.

    A missing code is a value of the dataset's own schema (for example ``Not reported`` in the
    JudgmentBench annotator table), documented with its source in the mapping. A fixture holds it
    so that the loader's missing-code handling is tested; it is not row text.
    """
    from annotation_autopsy.ingest.study.field_mapping import read_study_mapping

    folders = sorted((root / "data" / "study_datasets").glob("*/field_mapping.md"))
    codes: set[str] = set()
    for path in folders:
        if dataset_ids is not None and path.parent.name not in set(dataset_ids):
            continue
        mapping = read_study_mapping(path)
        for group in mapping.groups.values():
            codes.update(code for column in group.columns for code in column.missing_codes if isinstance(code, str))
    return codes
