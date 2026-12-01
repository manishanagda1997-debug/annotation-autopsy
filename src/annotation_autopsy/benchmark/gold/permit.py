"""The gold-key write gate (design Mechanism 2; Req 19.5 to 19.8).

``permit_for_write`` resolves the output folder (links included) and tests, without Git, whether it lies under the
repository root. Outside the repository it gives a ``GoldPermit`` with basis ``outside_repository``. Inside, it
gives one with basis ``verified_lock`` only when ``verify_lock`` passes for the lock arguments; otherwise
``Withheld``, and the case input is still written. A path that cannot be resolved counts as inside. Only this
module can build a ``GoldPermit``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from annotation_autopsy.benchmark.commitment import CommitmentPaths, LockRefused
from annotation_autopsy.benchmark.lock import verify_lock
from annotation_autopsy.benchmark.tools.paths import is_under_repository

_TOKEN = object()


@dataclass(frozen=True)
class GoldPermit:
    basis: Literal["verified_lock", "outside_repository"]
    committed_gold_key_sha256: str | None = None
    _token: object = field(repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self._token is not _TOKEN:
            raise TypeError("a GoldPermit is built only by permit_for_write")


@dataclass(frozen=True)
class Withheld:
    reason: Literal["inside_repository_no_verified_lock"] = "inside_repository_no_verified_lock"


@dataclass(frozen=True)
class LockArgs:
    lock_path: Path
    answers: Path
    commitment: CommitmentPaths
    round_number: int


def permit_for_write(output_folder: Path, repo_root: Path, lock: LockArgs | None) -> GoldPermit | Withheld:
    if not is_under_repository(output_folder, repo_root):
        return GoldPermit("outside_repository", None, _TOKEN)
    if lock is None:
        return Withheld()
    try:
        verified = verify_lock(lock.lock_path, lock.answers, lock.commitment, lock.round_number)
    except LockRefused:
        return Withheld()
    return GoldPermit("verified_lock", verified.gold_key_sha256, _TOKEN)
