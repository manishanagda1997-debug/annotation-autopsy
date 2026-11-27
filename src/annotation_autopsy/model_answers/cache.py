"""The cache key of a stored response (Requirement 7, criterion 7).

A stored response is reused without a new request only when the key is identical in all eight parts:
the run type (dataset or capability, so the two never share a key), the provider, the exact requested model ID, the Prompt_Template version, the Prompt_Hash, the SHA-256 of
the Case_Input, the Settings_Hash and the Output_Schema version. A response is never reused when any one
part differs. Only a response that was received (a valid, invalid or refused answer) can be reused. A
failed attempt holds no response.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any, Final

RECEIVED_STATUSES: Final[frozenset[str]] = frozenset({"ok", "invalid", "refused"})
KEY_PARTS: Final[tuple[str, ...]] = (
    "run_type",
    "provider",
    "model_id",
    "template_version",
    "prompt_sha256",
    "case_input_sha256",
    "settings_sha256",
    "schema_version",
)


@dataclass(frozen=True)
class CacheKey:
    run_type: str
    provider: str
    model_id: str
    template_version: str
    prompt_sha256: str
    case_input_sha256: str
    settings_sha256: str
    schema_version: str

    def as_dict(self) -> dict[str, str]:
        return asdict(self)

    def sha256(self) -> str:
        text = json.dumps(self.as_dict(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


def key_from_record(record: Mapping[str, Any]) -> CacheKey | None:
    """The cache key stored in a Run_Record, or ``None`` when it is absent or incomplete."""
    stored = record.get("cache_key")
    if not isinstance(stored, Mapping) or set(stored) != set(KEY_PARTS):
        return None
    if any(not isinstance(stored[name], str) or not stored[name] for name in KEY_PARTS):
        return None
    return CacheKey(**{name: stored[name] for name in KEY_PARTS})


def find_reusable(
    records: Iterable[Mapping[str, Any]],
    key: CacheKey,
    case_key: str,
    verify: Callable[[Mapping[str, Any]], bool],
) -> Mapping[str, Any] | None:
    """The first stored record of ``case_key`` with an identical key, a received response and a file that verifies."""
    for record in records:
        if record.get("case_key") != case_key or record.get("status") not in RECEIVED_STATUSES:
            continue
        if key_from_record(record) == key and verify(record):
            return record
    return None
