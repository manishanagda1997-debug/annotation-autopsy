"""Conversation reserves: a fixed split of every conversation into a dev reserve and a held-out reserve (Req 29).

The split is made over the full set of conversation ids in the Operational_Table before any Family_File exists,
so it never depends on a planned scenario. Each id gets the key SHA-256 of ``"<seed>|<id>"`` (UTF-8), read as
lowercase hexadecimal; ids are ordered by that key and then by the id as a number, and the first ``dev_count`` ids
form the dev reserve. Ids are used exactly as the table holds them: digits only, no other normalisation.

The committed Reserve_File is the record of the split. ``check_reserves`` rebuilds the split from the file's seed
and dev count and the current table ids, and lists every difference by check name; it never repairs a file.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_bytes
from annotation_autopsy.benchmark.tools.output import BenchmarkError, BenchmarkErrors
from annotation_autopsy.benchmark.vocab import CheckName, ConversationId, FileLabel, MsgId, Split

KIND = "conversation_reserves"
ALGORITHM = "sha256-seed-id-v1"
FILE_NAME = "conversation_reserves.json"


def reserve_key(seed: int, conversation_id: str) -> tuple[str, int]:
    """The sort key of one id: the SHA-256 of ``"<seed>|<id>"``, then the id as a number."""
    return hashlib.sha256(f"{seed}|{conversation_id}".encode("utf-8")).hexdigest(), int(conversation_id)


def ids_sha256(ids: Iterable[str]) -> str:
    """SHA-256 of the canonical JSON list of the ids in numeric order: the fingerprint of the source population."""
    return sha256_bytes(canonical_json_bytes(sorted(ids, key=int)))


def source_ids(values: Iterable[object]) -> list[str]:
    """The distinct conversation ids of the table column, each checked as a ``ConversationId``."""
    return sorted({str(ConversationId(str(v))) for v in values}, key=int)


def split_ids(ids: Sequence[str], seed: int, dev_count: int) -> tuple[list[str], list[str]]:
    """The dev and held-out reserves, each in numeric order. ``ids`` must be distinct."""
    if len(set(ids)) != len(ids):
        raise ValueError("conversation ids are not distinct")
    if not 0 < dev_count < len(ids):
        raise ValueError("dev_count must leave both reserves non-empty")
    ordered = sorted(ids, key=lambda c: reserve_key(seed, c))
    return sorted(ordered[:dev_count], key=int), sorted(ordered[dev_count:], key=int)


class ReserveSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    operational_table_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    conversation_count: int = Field(ge=2)
    conversation_ids_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReserveFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    kind: Literal["conversation_reserves"]
    algorithm: Literal["sha256-seed-id-v1"]
    seed: int
    dev_count: int = Field(ge=1)
    heldout_count: int = Field(ge=1)
    source: ReserveSource
    dev: tuple[str, ...]
    heldout: tuple[str, ...]

    def ids(self, split: Split) -> frozenset[str]:
        return frozenset(self.dev if split is Split.DEV else self.heldout)


def build_reserves(ids: Sequence[str], seed: int, dev_count: int, table_sha256: str) -> ReserveFile:
    dev, heldout = split_ids(ids, seed, dev_count)
    source = ReserveSource(operational_table_sha256=table_sha256, conversation_count=len(ids),
                           conversation_ids_sha256=ids_sha256(ids))
    return ReserveFile(schema_version=1, kind=KIND, algorithm=ALGORITHM, seed=seed, dev_count=len(dev),
                       heldout_count=len(heldout), source=source, dev=tuple(dev), heldout=tuple(heldout))


def reserve_bytes(reserves: ReserveFile) -> bytes:
    return canonical_json_bytes(reserves.model_dump(mode="json"))


def load_reserves(path: Path) -> ReserveFile:
    """The Reserve_File at ``path``; a missing, unreadable or invalid file stops with a usage error."""
    if not path.is_file():
        raise BenchmarkError(MsgId.INPUT_FILE_MISSING, file=FileLabel(path.name))
    try:
        return ReserveFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None


def structure_problems(reserves: ReserveFile) -> list[str]:
    """Checks that need no table: valid ids, no duplicates, no overlap, counts that match the lists and the source."""
    problems: list[str] = []
    every = (*reserves.dev, *reserves.heldout)
    try:
        for value in every:
            ConversationId(value)
    except ValueError:
        return ["reserve_id_invalid"]
    if len(set(reserves.dev)) != len(reserves.dev) or len(set(reserves.heldout)) != len(reserves.heldout):
        problems.append("reserve_duplicate_id")
    if set(reserves.dev) & set(reserves.heldout):
        problems.append("reserve_overlap")
    if (len(reserves.dev), len(reserves.heldout)) != (reserves.dev_count, reserves.heldout_count):
        problems.append("reserve_count_mismatch")
    if len(set(every)) != reserves.source.conversation_count or ids_sha256(set(every)) != reserves.source.conversation_ids_sha256:
        problems.append("reserve_source_mismatch")
    if not problems:
        dev, heldout = split_ids(sorted(set(every), key=int), reserves.seed, reserves.dev_count)
        if (tuple(dev), tuple(heldout)) != (reserves.dev, reserves.heldout):
            problems.append("reserve_not_reproduced")
    return problems


def table_problems(reserves: ReserveFile, table_ids: Iterable[str], table_sha256: str) -> list[str]:
    """Checks against the current Operational_Table: the same table bytes and the same set of conversation ids."""
    problems: list[str] = []
    ids = set(table_ids)
    if reserves.source.operational_table_sha256 != table_sha256:
        problems.append("reserve_table_changed")
    if ids != set(reserves.dev) | set(reserves.heldout) or ids_sha256(ids) != reserves.source.conversation_ids_sha256:
        problems.append("reserve_population_changed")
    return problems


def outside(reserves: ReserveFile, split: Split, conversation_ids: Iterable[str]) -> int:
    """How many of ``conversation_ids`` are not in the reserve of ``split``."""
    allowed = reserves.ids(split)
    return sum(1 for c in conversation_ids if c not in allowed)


def refuse(problems: Sequence[str], path: Path) -> None:
    """Stop with one ``reserve_problem`` message per problem; return when there is none."""
    if problems:
        raise BenchmarkErrors([BenchmarkError(MsgId.RESERVE_PROBLEM, file=FileLabel(path.name), check=CheckName(p)) for p in problems])
