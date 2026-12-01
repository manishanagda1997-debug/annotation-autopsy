"""Writing and reading the gold key, only with a genuine permit (design Mechanism 2; Req 19.6 to 19.8, 20.6).

``write_gold_key`` needs a ``GoldPermit``; ``read_gold_key`` needs a ``GoldPermit`` or a ``VerifiedLock``. Anything
else raises ``TypeError``. This guards against coding mistakes; it is not a security boundary, because any process
can open the file with its own tools.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from annotation_autopsy.benchmark.gold.permit import GoldPermit
from annotation_autopsy.benchmark.gold.schema import KIND, SCHEMA_VERSION, GoldKey, gold_key_document
from annotation_autopsy.benchmark.lock import VerifiedLock
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes


def gold_key_bytes(cases: Sequence[GoldKey]) -> bytes:
    return canonical_json_bytes(gold_key_document(list(cases)))


def write_gold_key(path: Path, cases: Sequence[GoldKey], permit: GoldPermit) -> None:
    if type(permit) is not GoldPermit:
        raise TypeError("writing the gold key needs a GoldPermit")
    path.write_bytes(gold_key_bytes(cases))


def read_gold_key(path: Path, permit: GoldPermit | VerifiedLock) -> list[GoldKey]:
    if type(permit) not in (GoldPermit, VerifiedLock):
        raise TypeError("reading the gold key needs a GoldPermit or a VerifiedLock")
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("kind") != KIND or document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("not a gold key file")
    return [GoldKey.model_validate(record) for record in document["cases"]]
