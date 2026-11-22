"""Property 21: generation records never change generated data (task 8.8).

Mechanism A: the pure splitter is run on the same Worker_Count_File with records that are present,
altered in every field except the stored SHA-256 of that file, and (for a wrong or missing hash)
refused. A static scan checks that only ``generation.py`` and ``splitting_input.py`` read a record.
"""

from __future__ import annotations

import ast
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.generation import GenerationSpec, run_generation
from annotation_autopsy.ingest.study.paths import (
    HASH_RECORD_NAME,
    RECORD_FILE_NAMES,
    SPLIT_GENERATION_RECORD_NAME,
    StudyPaths,
)
from annotation_autopsy.ingest.study.splitting import split_workers
from annotation_autopsy.ingest.study.splitting_input import WorkerCountFileError, verify_worker_count_file

SRC = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy"
COUNTS_NAME = "worker_counts.json"
READER_MODULES = {"generation.py", "splitting_input.py"}
RECORD_LITERAL_MODULES = {"paths.py", "records.py"}


class Rule:
    kind = "terciles"
    tie_rule = "boundary_value_to_lower_group"


def _record_json(sha: str | None, **over: object) -> bytes:
    entries: list[dict[str, object]] = []
    if sha is not None:
        entries.append({"file": COUNTS_NAME, "sha256": sha, "seed": 1})
    payload: dict[str, object] = {
        "schema_version": 1,
        "dataset_id": "ds1",
        "plan_version": "sampling-v1",
        "plan_sha256": "b" * 64,
        "generation_base_revision": "a" * 40,
        "generated_at_utc": "2025-01-01T00:00:00Z",
        "entries": entries or [{"file": "other.json", "sha256": "c" * 64, "seed": 1}],
    }
    payload.update(over)
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def _split_from(folder: Path, record_bytes: bytes | None, counts: dict[str, int], seed: int) -> str:
    data = json.dumps(counts, sort_keys=True).encode("utf-8")
    counts_file = folder / COUNTS_NAME
    counts_file.write_bytes(data)
    record = folder / HASH_RECORD_NAME
    if record_bytes is not None:
        record.write_bytes(record_bytes)
    verified = json.loads(verify_worker_count_file(counts_file, record))
    split = split_workers(verified, Rule(), seed)
    return json.dumps({"d": split.development, "e": split.evaluation}, sort_keys=True)


@settings(max_examples=25, deadline=None)
@given(
    counts=st.dictionaries(st.text("abcdef0123", min_size=1, max_size=4), st.integers(1, 20), min_size=1, max_size=25),
    seed=st.integers(0, 10_000),
    time=st.sampled_from(["2025-01-01T00:00:00Z", "2031-12-31T23:59:59Z"]),
    revision=st.sampled_from(["a" * 40, "f" * 40]),
    extra=st.booleans(),
)
def test_property_21_splitter_ignores_every_record_field_but_the_hash(
    counts: dict[str, int], seed: int, time: str, revision: str, extra: bool
) -> None:
    """**Validates: Requirements 12.24, 12.27, 20.28, 20.30**"""
    sha = hashlib.sha256(json.dumps(counts, sort_keys=True).encode("utf-8")).hexdigest()
    altered = json.loads(_record_json(sha, generated_at_utc=time, generation_base_revision=revision, plan_sha256="e" * 64))
    if extra:
        altered["entries"].append({"file": "worker_sample.json", "sha256": "d" * 64, "seed": 99})
    results = set()
    for record in (_record_json(sha), (json.dumps(altered) + "\n").encode("utf-8")):
        with tempfile.TemporaryDirectory() as folder:
            results.add(_split_from(Path(folder), record, counts, seed))
    assert len(results) == 1


@pytest.mark.parametrize("record_kind", ["wrong_sha", "no_entry", "absent"])
def test_wrong_or_missing_hash_stops_before_any_write(tmp_path: Path, record_kind: str) -> None:
    counts = {"w1": 1, "w2": 2}
    record = {"wrong_sha": _record_json("0" * 64), "no_entry": _record_json(None), "absent": None}[record_kind]
    with pytest.raises(WorkerCountFileError):
        _split_from(tmp_path, record, counts, 1)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([COUNTS_NAME, *([HASH_RECORD_NAME] if record else [])])


def _git(args: list[str]) -> str:
    return "a" * 40 + "\n" if args[0] == "rev-parse" else ""


@pytest.mark.parametrize("other_state", ["absent", "present", "altered"])
def test_generated_data_does_not_depend_on_other_records(tmp_path: Path, other_state: str) -> None:
    layout = StudyPaths(tmp_path)
    other = layout.generation_record_path("ds1", "split-v1", SPLIT_GENERATION_RECORD_NAME)
    if other_state != "absent":
        other.parent.mkdir(parents=True)
        other.write_bytes(_record_json("0" * 64, generated_at_utc="1999-01-01T00:00:00Z") if other_state == "altered" else _record_json("1" * 64))
    spec = GenerationSpec("worker_file", "ds1", "sampling-v1", "data/study_datasets/ds1/plans/sampling-v1/sampling_plan.json", "b" * 64, 7, "hash_only")
    files = {"worker_sample.json": b'{"a": 1}\n', "worker_counts.json": b'{"a": 2}\n'}
    result = run_generation(layout, spec, _git, lambda: datetime(2025, 1, 2, tzinfo=timezone.utc), lambda: files)
    assert {p.name: p.read_bytes() for p in result.data_paths} == files


# ------------------------------------------------------------ static scan


def _modules() -> list[Path]:
    return [p for p in sorted(SRC.rglob("*.py")) if "__pycache__" not in p.parts]


def _reads_record(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "read_record" for a in node.names):
            return True
        if isinstance(node, ast.Attribute) and node.attr == "read_record":
            return True
        if isinstance(node, ast.Name) and node.id == "read_record":
            return True
    return False


def _record_literals(tree: ast.AST) -> list[str]:
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.rsplit("/", 1)[-1] in RECORD_FILE_NAMES
    ]


def test_only_two_modules_read_a_record_or_name_a_record_file() -> None:
    readers: list[str] = []
    literals: list[str] = []
    for path in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        relative = path.relative_to(SRC).as_posix()
        if path.name == "records.py" and path.parent.name == "study":
            continue  # defines read_record
        if _reads_record(tree) and not (path.name in READER_MODULES and path.parent.name == "study"):
            readers.append(relative)
        if _record_literals(tree) and not (path.name in RECORD_LITERAL_MODULES and path.parent.name == "study"):
            literals.append(relative)
    assert readers == [], f"read_record used outside generation.py and splitting_input.py: {readers}"
    assert literals == [], f"record file names spelled outside paths.py and records.py: {literals}"


def test_static_scan_detects_a_violation() -> None:
    assert _reads_record(ast.parse("from annotation_autopsy.ingest.study.records import read_record"))
    assert _reads_record(ast.parse("records.read_record(p)"))
    assert _record_literals(ast.parse("p = d / 'hash_record.json'"))
    assert not _reads_record(ast.parse("existing_paths([p])"))
