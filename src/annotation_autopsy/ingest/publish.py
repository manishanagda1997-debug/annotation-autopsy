"""The only writer of results/dices_validation/.

Both files are rendered in memory and written to temp files first. Only then is
each moved into place, so a failure before the first move changes nothing.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.evidence import EVIDENCE_JSON, EVIDENCE_MD, render_evidence_markdown


def _temp_with(folder: Path, data: bytes) -> Path:
    fd, name = tempfile.mkstemp(dir=folder, prefix=".evidence-", suffix=".tmp")
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return Path(name)


def write_atomic_pair(first: tuple[Path, bytes], second: tuple[Path, bytes]) -> None:
    temps: list[Path] = []
    try:
        for dest, data in (first, second):
            temps.append(_temp_with(dest.parent, data))
    except BaseException:
        for tmp in temps:
            tmp.unlink(missing_ok=True)
        raise
    os.replace(temps[0], first[0])
    os.replace(temps[1], second[0])


def evidence_bytes(evidence: Mapping[str, JsonValue]) -> tuple[bytes, bytes]:
    text = json.dumps(evidence, indent=2) + "\n"
    return text.encode("utf-8"), render_evidence_markdown(evidence).encode("utf-8")


def publish_evidence(out_dir: Path, evidence: Mapping[str, JsonValue]) -> None:
    json_bytes, md_bytes = evidence_bytes(evidence)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_atomic_pair((out_dir / EVIDENCE_JSON, json_bytes), (out_dir / EVIDENCE_MD, md_bytes))