"""DICES worker split (Requirement 16): rater IDs divided into a development and an evaluation group.

Reads the rater IDs from the DICES cohort file only (through ``read_cohort_file``). It reads no
demographic data, no raw file and no operational table. Each cohort is ordered by SHA-256 of
``"{seed}|{cohort name}|{rater id}"`` (method ``sha256-order-v1``); the development group takes
the first ``len // 2`` raters of each cohort, so ``retained_104`` gives 52 and 52 and
``removed_19`` gives 9 and 10. The split file holds no time and no revision. The generation time
and the Generation_Base_Revision live in the split generation record next to it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from annotation_autopsy.ingest.fileio import sha256_file, write_bytes_atomic
from annotation_autopsy.ingest.identity import GitRunner, format_utc, read_revision, utc_now
from annotation_autopsy.ingest.study.guard import GuardError, GuardSpec, guarded_changes
from annotation_autopsy.reference.cohorts import CohortSet, read_cohort_file

METHOD = "sha256-order-v1"
SPLIT_FILE_NAME = "dices350_worker_split.json"
RECORD_FILE_NAME = "dices350_split_generation_record.json"
COHORT_FILE_NAME = "dices350_cohorts.json"
SPLIT_COHORTS: tuple[str, ...] = ("retained_104", "removed_19")
EXPECTED_SIZES: dict[str, int] = {"retained_104": 104, "removed_19": 19}
REMOVED_DESCRIPTION = "human participants flagged by the dataset authors for quality concerns"


class DicesSplitError(Exception):
    """The split was refused. Nothing was written by the failing step."""


@dataclass(frozen=True)
class DicesSplit:
    seed: int
    cohort_sha256: str
    development: dict[str, tuple[str, ...]]  # cohort name -> rater IDs
    evaluation: dict[str, tuple[str, ...]]

    def group_ids(self, group: str) -> list[str]:
        side = self.development if group == "development" else self.evaluation
        return [rater for name in SPLIT_COHORTS for rater in side[name]]


@dataclass(frozen=True)
class GenerationOutcome:
    written: bool  # False when the split file already held the same bytes
    split_path: Path
    record_path: Path


def order_by_seed(items: Sequence[str], seed: int, label: str) -> list[str]:
    """Items sorted by ``sha256(f"{seed}|{label}|{item}")``; ties break on the item text."""
    def key(item: str) -> tuple[str, str]:
        return hashlib.sha256(f"{seed}|{label}|{item}".encode("utf-8")).hexdigest(), item

    return sorted(items, key=key)


def split_cohort(ids: Sequence[str], seed: int, label: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Development part (the floor half) and evaluation part of one cohort."""
    ordered = order_by_seed(ids, seed, label)
    half = len(ordered) // 2
    return tuple(ordered[:half]), tuple(ordered[half:])


def build_dices_split(cohorts: CohortSet, cohort_sha256: str, seed: int) -> DicesSplit:
    """Pure split of ``retained_104`` and ``removed_19``; ``all_123`` must be their union."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise DicesSplitError("the seed must be an integer")
    parts = {name: cohorts.members(name) for name in SPLIT_COHORTS}
    everyone = [rater for name in SPLIT_COHORTS for rater in parts[name]]
    if len(set(everyone)) != len(everyone):
        raise DicesSplitError("a rater ID appears twice in the two cohorts")
    if set(cohorts.all_123) != set(everyone) or len(cohorts.all_123) != len(everyone):
        raise DicesSplitError("all_123 is not the union of retained_104 and removed_19")
    development: dict[str, tuple[str, ...]] = {}
    evaluation: dict[str, tuple[str, ...]] = {}
    for name in SPLIT_COHORTS:
        development[name], evaluation[name] = split_cohort(parts[name], seed, name)
    return DicesSplit(seed, cohort_sha256, development, evaluation)


def split_file_bytes(split: DicesSplit) -> bytes:
    """The split file: no generation time, no revision."""
    sizes = {name: {"development": len(split.development[name]), "evaluation": len(split.evaluation[name])}
             for name in SPLIT_COHORTS}
    payload = {
        "schema_version": 1,
        "method": METHOD,
        "seed": split.seed,
        "cohort_file_sha256": split.cohort_sha256,
        "description": (
            "Development and evaluation groups of the DICES raters, stratified by cohort. "
            f"removed_19: {REMOVED_DESCRIPTION}."
        ),
        "group_sizes": sizes,
        "groups": {"development": split.group_ids("development"), "evaluation": split.group_ids("evaluation")},
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def record_file_bytes(split_sha256: str, seed: int, revision: str, generated_at_utc: str) -> bytes:
    payload = {
        "schema_version": 1,
        "generation_base_revision": revision,
        "generated_at_utc": generated_at_utc,
        "entries": [{"file": SPLIT_FILE_NAME, "sha256": split_sha256, "seed": seed}],
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def recorded_cohort_sha256(evidence_path: Path) -> str:
    """``dataset.cohort_file_sha256`` of the committed DICES evidence report."""
    try:
        value = json.loads(evidence_path.read_text(encoding="utf-8"))["dataset"]["cohort_file_sha256"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DicesSplitError(f"the recorded cohort file hash cannot be read from {evidence_path}: {exc}") from exc
    if not isinstance(value, str) or not value:
        raise DicesSplitError(f"{evidence_path} holds no cohort file hash")
    return value


def read_checked_cohorts(cohort_file: Path, expected_sha256: str) -> tuple[CohortSet, str]:
    """Read the cohort file after its hash and its cohort sizes pass; otherwise raise."""
    if not cohort_file.is_file():
        raise DicesSplitError(f"the DICES cohort file is missing: {cohort_file}")
    observed = sha256_file(cohort_file)
    if observed != expected_sha256:
        raise DicesSplitError(
            f"the DICES cohort file fails its recorded hash: expected {expected_sha256}, observed {observed}"
        )
    try:
        cohorts, _ = read_cohort_file(cohort_file)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DicesSplitError(f"the DICES cohort file cannot be read: {exc}") from exc
    for name, size in EXPECTED_SIZES.items():
        if len(cohorts.members(name)) != size:
            raise DicesSplitError(f"{name} holds {len(cohorts.members(name))} raters, expected {size}")
    return cohorts, observed


def _relative_posix(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        raise DicesSplitError(f"{path} is not inside the repository {repo_root}") from None


def check_guard(git: GitRunner, repo_root: Path, cohort_file: Path) -> None:
    """Refuse, naming each path, when a guarded path or the cohort file has uncommitted changes."""
    spec = GuardSpec(dataset_id=None, extra_files=(_relative_posix(cohort_file, repo_root),))
    try:
        changed = guarded_changes(git, spec)
    except GuardError as exc:
        raise DicesSplitError(str(exc)) from exc
    if changed:
        raise DicesSplitError("uncommitted changes in guarded paths: " + ", ".join(changed))


def generate_dices_split(
    repo_root: Path,
    cohort_file: Path,
    evidence_file: Path,
    out_dir: Path,
    seed: int,
    git: GitRunner,
    now: Callable[[], datetime] = utc_now,
) -> GenerationOutcome:
    """Guard, check the cohort file, build the split, then write the split file and its record.

    An existing split file with equal bytes is left alone. An existing split file with other
    bytes makes the run refuse. Nothing is written when any step before the write fails.
    """
    check_guard(git, repo_root, cohort_file)
    cohorts, cohort_sha = read_checked_cohorts(cohort_file, recorded_cohort_sha256(evidence_file))
    data = split_file_bytes(build_dices_split(cohorts, cohort_sha, seed))
    split_path, record_path = out_dir / SPLIT_FILE_NAME, out_dir / RECORD_FILE_NAME
    if split_path.exists() and split_path.read_bytes() != data:
        raise DicesSplitError(f"{split_path} exists with different content; it is not replaced")
    if split_path.exists() and record_path.exists():
        return GenerationOutcome(False, split_path, record_path)
    try:
        revision = read_revision(git)
    except Exception as exc:
        raise DicesSplitError(f"the Generation_Base_Revision cannot be read: {exc}") from exc
    record = record_file_bytes(hashlib.sha256(data).hexdigest(), seed, revision, format_utc(now()))
    out_dir.mkdir(parents=True, exist_ok=True)
    wrote_split = not split_path.exists()
    try:
        if wrote_split:
            write_bytes_atomic(split_path, data)
        write_bytes_atomic(record_path, record)
    except BaseException:
        if wrote_split:
            split_path.unlink(missing_ok=True)
        raise
    return GenerationOutcome(True, split_path, record_path)
