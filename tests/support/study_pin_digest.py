"""Pin_Digest helpers for tests: an independent oracle and builders of digested approved Pin_Files.

``oracle_digest`` re-implements the digest rule of R3.47 with only the standard library
(SHA-256 of canonical JSON of the whole document without ``approval.approved_pin_sha256``), so a
test can compare it with ``pinning.pin_digest`` instead of trusting that function.
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

from annotation_autopsy.ingest.study.docs import PinFile


def oracle_digest(document: dict[str, Any]) -> str:
    """Digest of a Pin_File document given as a plain dict (any key order)."""
    trimmed = copy.deepcopy(document)
    trimmed["approval"].pop("approved_pin_sha256", None)
    text = json.dumps(trimmed, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def with_digest(pin: PinFile) -> PinFile:
    """Return ``pin`` with ``approval.approved_pin_sha256`` set to the oracle digest of its other fields."""
    digest = oracle_digest(pin.model_dump(mode="json"))
    return pin.model_copy(update={"approval": pin.approval.model_copy(update={"approved_pin_sha256": digest})})


def data_with_digest(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a Pin_File dict whose approval holds the oracle digest (the model fills defaults first)."""
    document = PinFile.model_validate(data).model_dump(mode="json")
    document["approval"]["approved_pin_sha256"] = oracle_digest(document)
    return document
