"""Stage 6 input verification: read only the approved Stage 5 files and check them before use (design section 2.1).

Checks, in order, before any row is returned:

1. ``freeze_record.json`` is a ``freeze-v1`` record whose items include every approved Stage 5 file it covers, and
   each of those files has the recorded SHA-256 (``rules_v1.json``, ``applicability.json``, ``real_<dataset>.json``).
2. Every line of ``evaluation_record.jsonl`` carries the right ``previous`` value: the SHA-256 of the freeze record
   bytes followed by every earlier line (the Stage 5 chain rule, re-implemented here so no Stage 5 module is imported).
3. ``predictions_evaluation.csv`` and each ``real_<dataset>_evaluation.json`` have the SHA-256 that the evaluation
   record lists for them.

Only these files are opened, read-only. An error names the file and the check, never a value read from a file.
Source worker IDs stay in memory inside the returned rows and are never written or logged by this module.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.watch.formats import PATTERN_CODES

FREEZE_RECORD = "data/pattern_analysis/freeze_record.json"
EVALUATION_RECORD = "data/pattern_analysis/evaluation_record.jsonl"
RULES = "data/pattern_analysis/rules_v1.json"
PREDICTIONS = "data/pattern_analysis/predictions_evaluation.csv"
APPLICABILITY = "results/pattern_analysis/applicability.json"
REAL_DATASETS = ("crowdspeech", "dices350", "goemotions", "judgmentbench", "measuring_hate_speech", "privacyalign")
PREDICTION_COLUMNS = ["worker_id", "definition", "status", "values_json", "reason"]
STATUSES = ("fires", "does_not_fire", "insufficient_data", "unavailable")


class InputError(RuntimeError):
    """A Stage 5 input that fails a check. The message names the file and the check only."""

    def __init__(self, file: str, check: str) -> None:
        self.file, self.check = file, check
        super().__init__(f"{file}: {check}")


@dataclass(frozen=True)
class PredictionRow:
    """One simulated worker-and-pattern summary (not task-level evidence). ``source_worker_id`` stays in memory."""

    row_number: int
    source_worker_id: str = field(repr=False)
    definition: str
    status: str
    values: dict[str, Any] = field(repr=False)


@dataclass(frozen=True)
class Stage5Inputs:
    rules_version: str
    rules: dict[str, Any]
    predictions: list[PredictionRow]
    applicability: dict[str, Any]
    real_results: dict[str, Any]  # name of the file -> parsed content
    sources: dict[str, str]  # repository-relative name -> SHA-256 of the bytes read
    evaluation_chain_ref: str  # SHA-256 of the freeze record bytes and every evaluation line


def _read(root: Path, name: str) -> bytes:
    try:
        return (root / name).read_bytes()
    except OSError:
        raise InputError(name, "missing or unreadable") from None


def _json(name: str, data: bytes) -> Any:  # noqa: ANN401
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InputError(name, "not valid UTF-8 JSON") from None


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _freeze_items(root: Path) -> tuple[bytes, dict[str, str]]:
    raw = _read(root, FREEZE_RECORD)
    record = _json(FREEZE_RECORD, raw)
    if (not isinstance(record, dict) or set(record) != {"hash", "items", "record_version"} or record["hash"] != "sha256"
            or record["record_version"] != "freeze-v1" or not isinstance(record["items"], dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in record["items"].items())):
        raise InputError(FREEZE_RECORD, "not a freeze-v1 record")
    return raw, record["items"]


def _chain(root: Path, freeze_raw: bytes) -> tuple[dict[str, str], str]:
    """Verify every ``previous`` value; return each listed output's SHA-256 and the chain reference."""
    try:
        text = _read(root, EVALUATION_RECORD).decode("utf-8")
    except UnicodeDecodeError:
        raise InputError(EVALUATION_RECORD, "not valid UTF-8") from None
    lines = text.splitlines(keepends=True)
    outputs: dict[str, str] = {}
    digest = hashlib.sha256(freeze_raw)
    for number, line in enumerate(lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            raise InputError(EVALUATION_RECORD, f"line {number} is not valid JSON") from None
        if (not isinstance(entry, dict) or set(entry) != {"step", "outputs", "previous"} or not isinstance(entry["outputs"], dict)
                or not isinstance(entry["previous"], str)):
            raise InputError(EVALUATION_RECORD, f"line {number} is not a step line")
        if entry["previous"] != digest.hexdigest():
            raise InputError(EVALUATION_RECORD, f"line {number} breaks the chain")
        for name, sha in entry["outputs"].items():
            if not isinstance(name, str) or not isinstance(sha, str):
                raise InputError(EVALUATION_RECORD, f"line {number} has a malformed output")
            outputs[name] = sha
        digest.update(line.encode("utf-8"))
    if not lines:
        raise InputError(EVALUATION_RECORD, "empty")
    return outputs, digest.hexdigest()


def _checked(root: Path, name: str, expected: str | None, record: str) -> bytes:
    if expected is None:
        raise InputError(name, f"not listed in {record}")
    data = _read(root, name)
    if _sha(data) != expected:
        raise InputError(name, f"SHA-256 differs from {record}")
    return data


def _predictions(data: bytes) -> list[PredictionRow]:
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8"), newline=""))
        if reader.fieldnames != PREDICTION_COLUMNS:
            raise InputError(PREDICTIONS, "unexpected columns")
        rows = []
        for number, raw in enumerate(reader, start=2):
            if raw["status"] not in STATUSES:
                raise InputError(PREDICTIONS, f"row {number} has an unknown status")
            try:
                values = json.loads(raw["values_json"]) if raw["values_json"] else {}
            except json.JSONDecodeError:
                raise InputError(PREDICTIONS, f"row {number} has malformed values_json") from None
            if not isinstance(values, dict) or not raw["worker_id"] or not raw["definition"]:
                raise InputError(PREDICTIONS, f"row {number} is malformed")
            rows.append(PredictionRow(number, raw["worker_id"], raw["definition"], raw["status"], values))
    except UnicodeDecodeError:
        raise InputError(PREDICTIONS, "not valid UTF-8") from None
    if not rows:
        raise InputError(PREDICTIONS, "no rows")
    return rows


def read_stage5_inputs(root: Path) -> Stage5Inputs:
    """Verify and read the approved Stage 5 inputs. Raises InputError naming the file and check."""
    freeze_raw, items = _freeze_items(root)
    outputs, chain_ref = _chain(root, freeze_raw)
    sources: dict[str, str] = {FREEZE_RECORD: _sha(freeze_raw), EVALUATION_RECORD: _sha(_read(root, EVALUATION_RECORD))}

    rules_raw = _checked(root, RULES, items.get(RULES), "the freeze record")
    rules = _json(RULES, rules_raw)
    if not isinstance(rules, dict) or not rules:
        raise InputError(RULES, "not a rules object")
    sources[RULES] = _sha(rules_raw)

    applicability_raw = _checked(root, APPLICABILITY, items.get(APPLICABILITY), "the freeze record")
    applicability = _json(APPLICABILITY, applicability_raw)
    if not isinstance(applicability, dict):
        raise InputError(APPLICABILITY, "not an object")
    sources[APPLICABILITY] = _sha(applicability_raw)

    real: dict[str, Any] = {}
    for dataset in REAL_DATASETS:
        name = f"results/pattern_analysis/real_{dataset}.json"
        if name in items:
            data = _checked(root, name, items[name], "the freeze record")
            real[name], sources[name] = _json(name, data), _sha(data)
        evaluated = f"results/pattern_analysis/real_{dataset}_evaluation.json"
        if evaluated in outputs:
            data = _checked(root, evaluated, outputs[evaluated], "the evaluation record")
            real[evaluated], sources[evaluated] = _json(evaluated, data), _sha(data)

    predictions_raw = _checked(root, PREDICTIONS, outputs.get(PREDICTIONS), "the evaluation record")
    sources[PREDICTIONS] = _sha(predictions_raw)
    rows = _predictions(predictions_raw)
    rules_version = rules.get("rules_version")
    if not isinstance(rules_version, str) or not rules_version:
        raise InputError(RULES, "no rules_version")
    if {r.definition for r in rows} - set(PATTERN_CODES) or not set(PATTERN_CODES) <= set(rules):
        raise InputError(PREDICTIONS, "a row names a rule that the rules file does not define")
    return Stage5Inputs(rules_version, rules, rows, applicability, real, dict(sorted(sources.items())), chain_ref)
