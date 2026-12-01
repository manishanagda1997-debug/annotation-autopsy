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
from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_bytes, sha256_file


def gold_key_bytes(cases: Sequence[GoldKey]) -> bytes:
    return canonical_json_bytes(gold_key_document(list(cases)))


def write_gold_key(path: Path, cases: Sequence[GoldKey], permit: GoldPermit) -> None:
    if type(permit) is not GoldPermit:
        raise TypeError("writing the gold key needs a GoldPermit")
    path.write_bytes(gold_key_bytes(cases))


def read_gold_key(path: Path, permit: GoldPermit | VerifiedLock) -> list[GoldKey]:
    if type(permit) not in (GoldPermit, VerifiedLock):
        raise TypeError("reading the gold key needs a GoldPermit or a VerifiedLock")
    if type(permit) is VerifiedLock and (not path.is_file() or sha256_file(path) != permit.gold_key_sha256):
        raise ValueError("the gold key is not the one the commitment record holds")
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("kind") != KIND or document.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("not a gold key file")
    return [GoldKey.model_validate(record) for record in document["cases"]]




def gold_key_problem(lock: VerifiedLock, gold_path: Path, case_input: Path, rebuilt: tuple[bytes, bytes] | None) -> str | None:
    """Why the gold key on disk cannot be used after a verified lock, or None.

    ``rebuilt`` is the case input and gold key that the committed author files give when built again in memory now.
    Three things must agree: that rebuild, the gold-key hash in the round's commitment record (pushed by the owner
    before labelling and confirmed against the pushed copy), and the gold key on disk. So neither a gold key edited
    after the commitment nor a wrong hash written into the record before it can pass. Matching case ids alone is
    never enough, because a gold judgement can change under an unchanged case id."""
    if type(lock) is not VerifiedLock:
        raise TypeError("checking the gold key needs a VerifiedLock")
    if rebuilt is None:
        return "author_files_do_not_build"
    case_bytes, gold_bytes = rebuilt
    if not case_input.is_file() or case_input.read_bytes() != case_bytes:
        return "case_input_not_reproduced"
    if sha256_bytes(gold_bytes) != lock.gold_key_sha256:
        return "committed_gold_hash_wrong"
    if not gold_path.is_file() or gold_path.is_symlink():
        return "gold_key_missing"
    if gold_path.read_bytes() != gold_bytes:
        return "gold_key_stale"
    return None
