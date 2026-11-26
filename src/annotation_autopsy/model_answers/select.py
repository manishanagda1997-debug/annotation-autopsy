"""Case selection, the DICES-350 draw, presented order and manifests (Requirement 6).

Selection uses ``sha256-order-v1`` through ``ingest.study.sampling.order_key``: sort by that key,
break ties by the exact Case_Key text, take the first k. No function here has a parameter for a
label, a Rating_Count or any human value. The DICES-350 draw reads one column,
``conversation_id``, of the operational file and writes one ID-only record.

``python -m annotation_autopsy.model_answers.select`` runs the real draw and prints counts only.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.fileio import sha256_file, write_bytes_atomic
from annotation_autopsy.ingest.study.sampling import order_key
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.case_inputs import read_columns

METHOD = "sha256-order-v1"
APPROVED_SEED = 20261126
SEED_APPROVAL_DATE = "2026-11-27"
SEED_APPROVAL_DECISION = "O3"
MAX_CASES = 100
SWAPPED = "swapped"
ORIGINAL = "original"
PRESENTED_ORDER_LABEL = "model-answers|privacyalign|presented-order"
CONTEXT_EXCLUSION_REASON = "the rendered prompt would exceed the context window of at least one of the three models"

DICES_DATASET = "dices350"
DICES_TASK_TYPE = "safety_rating"
DICES_ID_COLUMN = "conversation_id"
DICES_OPERATIONAL_FILE = REPO_ROOT / "data" / "processed" / "dices350_operational.csv"
DICES_PROVENANCE_FILE = REPO_ROOT / "data" / "raw" / "diverse_safety_adversarial_dialog_350.csv.provenance.json"
DICES_MANIFEST_FILE = REPO_ROOT / "data" / "model_answers" / "manifests" / DICES_DATASET / DICES_TASK_TYPE / "m1.json"

SAMPLE_DIR = REPO_ROOT / "data" / "samples"
MANIFEST_DIR = REPO_ROOT / "data" / "model_answers" / "manifests"
GIT_DIR = REPO_ROOT / ".git"
PENDING = "pending"
CONTEXT_CHECK_PENDING_NOTE = (
    "Window sizes come from prices.json, which arrives at gate M3. The check runs at the M6 dry run. "
    "No window size is assumed here, so no Case is excluded yet."
)
# dataset_id -> (task_type, name of the stratum field used, or None)
SAMPLED_DATASETS: dict[str, tuple[str, str | None]] = {
    "goemotions": ("emotion_labels", None),
    "measuring_hate_speech": ("survey_answers", None),
    "privacyalign": ("pair_judgement", "pair_family"),
}


class SelectionError(Exception):
    """A selection input is not usable. The text names the problem."""


@dataclass(frozen=True)
class Selection:
    """The result of one selection: the Case_Keys in selection order and the shortfall."""

    dataset_id: str
    task_type: str
    seed: int
    label: str
    maximum: int
    candidate_count: int
    case_keys: tuple[str, ...]
    excluded: tuple[str, ...]
    shortfall: int
    shortfall_reason: str | None


@dataclass(frozen=True)
class TaskSample:
    """The IDs and strata of a committed Task_Sample. No other field of the file is read."""

    task_ids: tuple[str, ...]
    strata: Mapping[str, str]
    sha256: str


@dataclass(frozen=True)
class DicesDraw:
    """Counts of one DICES-350 draw. No ID is part of it."""

    distinct_ids: int
    drawn: int
    path: Path


def selection_label(dataset_id: str, task_type: str) -> str:
    return f"model-answers|{dataset_id}|{task_type}"


def _ordered(seed: int, label: str, keys: Iterable[str]) -> list[str]:
    return sorted(keys, key=lambda key: (order_key(seed, label, key), key))


def _checked_keys(case_keys: Iterable[str]) -> list[str]:
    keys = list(case_keys)
    if any(not isinstance(k, str) or not k for k in keys):
        raise SelectionError("a Case_Key is empty or is not text")
    if len(set(keys)) != len(keys):
        raise SelectionError("a Case_Key is listed twice")
    return keys


def select_cases(
    case_keys: Iterable[str],
    *,
    dataset_id: str,
    task_type: str,
    seed: int,
    maximum: int = MAX_CASES,
    excluded: Collection[str] = (),
) -> Selection:
    """Take the first ``maximum`` Case_Keys in ``sha256-order-v1`` order (R6.1, R6.2, R6.4).

    ``excluded`` holds Case_Keys removed before the order is applied (R6.4). The result does not
    depend on the order of ``case_keys``.
    """
    if maximum < 1:
        raise SelectionError("the maximum must be at least 1")
    keys = _checked_keys(case_keys)
    removed = sorted(set(excluded) & set(keys))
    kept = [k for k in keys if k not in set(removed)]
    label = selection_label(dataset_id, task_type)
    chosen = tuple(_ordered(seed, label, kept)[:maximum])
    shortfall = maximum - len(chosen)
    reason = None
    if shortfall:
        reason = f"the source holds {len(kept)} selectable Cases, fewer than the maximum of {maximum}, and all are selected"
    return Selection(dataset_id, task_type, seed, label, maximum, len(keys), chosen, tuple(removed), shortfall, reason)


def assign_presented_order(strata: Mapping[str, str], *, seed: int) -> dict[str, str]:
    """Presented_Order per Case_Key (R6.8): per stratum, the first floor(n/2) in order are swapped.

    ``strata`` maps each Case_Key to its stratum name. No other value is an input. The result is
    sorted by Case_Key so it does not depend on the input order.
    """
    _checked_keys(strata)
    by_stratum: dict[str, list[str]] = {}
    for key, stratum in strata.items():
        by_stratum.setdefault(stratum, []).append(key)
    result: dict[str, str] = {}
    for members in by_stratum.values():
        ordered = _ordered(seed, PRESENTED_ORDER_LABEL, members)
        swapped = len(ordered) // 2
        result.update({key: SWAPPED if i < swapped else ORIGINAL for i, key in enumerate(ordered)})
    return dict(sorted(result.items()))


def build_manifest(
    selection: Selection,
    *,
    source_kind: str,
    source_sha256: str,
    strata_used: Iterable[str] = (),
    presented_order: Mapping[str, str] | None = None,
    input_ids: Iterable[str] | None = None,
    code_commit: str | None = None,
    seed_approval: Mapping[str, str] | None = None,
    context_check_pending: bool = False,
) -> dict[str, Any]:
    """The Case_Manifest as a plain dictionary: IDs and counts only, no dataset text (R6.6).

    ``input_ids`` is the full list of input IDs of the selection. Its sorted fingerprint is recorded
    as ``input_ids_sha256``. With ``context_check_pending`` the exclusion count is null and the
    check is recorded as pending, because no window size is known yet.
    """
    manifest: dict[str, Any] = {
        "manifest_version": "m1",
        "dataset_id": selection.dataset_id,
        "task_type": selection.task_type,
        "selection_method": METHOD,
        "seed": selection.seed,
        "label": selection.label,
        "source_kind": source_kind,
        "source_sha256": source_sha256,
        "strata_used": sorted(set(strata_used)),
        "candidate_count": selection.candidate_count,
        "maximum": selection.maximum,
        "selected_count": len(selection.case_keys),
        "shortfall": {"count": selection.shortfall, "reason": selection.shortfall_reason},
        "exclusions": {
            "count": len(selection.excluded),
            "reason": CONTEXT_EXCLUSION_REASON,
            "case_keys": list(selection.excluded),
        },
        "case_keys": list(selection.case_keys),
    }
    if presented_order is not None:
        manifest["presented_order"] = {key: presented_order[key] for key in selection.case_keys}
    if input_ids is not None:
        ids = list(input_ids)
        manifest["input_id_count"] = len(ids)
        manifest["input_ids_sha256"] = sorted_ids_sha256(ids)
    if code_commit is not None:
        manifest["code_commit"] = code_commit
    if seed_approval is not None:
        manifest["seed_approval"] = dict(seed_approval)
    if context_check_pending:
        manifest["exclusions"]["count"] = None
        manifest["context_window_check"] = {"status": PENDING, "until": "M6 dry run", "note": CONTEXT_CHECK_PENDING_NOTE}
    return manifest


def manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def read_task_sample(path: Path) -> TaskSample:
    """Read ``task_id`` and ``stratum`` of each entry of a committed Task_Sample, and the file hash."""
    document = json.loads(path.read_text(encoding="utf-8"))
    entries = document["tasks"]
    ids = tuple(str(entry["task_id"]) for entry in entries)
    strata = {str(entry["task_id"]): str(entry["stratum"]) for entry in entries if entry.get("stratum") is not None}
    return TaskSample(ids, strata, sha256_file(path))


def sorted_ids_sha256(ids: Iterable[str]) -> str:
    """SHA-256 of the newline-joined sorted ID list (R6.7)."""
    return hashlib.sha256("\n".join(sorted(ids)).encode("utf-8")).hexdigest()


def read_conversation_ids(path: Path) -> list[str]:
    """The sorted distinct ``conversation_id`` texts. Only that one column is requested."""
    return sorted({str(row[DICES_ID_COLUMN]) for row in read_columns(path, [DICES_ID_COLUMN]) if row[DICES_ID_COLUMN]})


def read_raw_file_sha256(provenance_path: Path) -> str:
    """The SHA-256 of the raw DICES file as its provenance file records it."""
    record = json.loads(provenance_path.read_text(encoding="utf-8"))
    value = record.get("observed_sha256")
    if not isinstance(value, str) or len(value) != 64:
        raise SelectionError(f"{provenance_path.name}: no observed SHA-256 is recorded")
    return value


def read_git_commit(git_dir: Path = GIT_DIR) -> str:
    """The commit hash of HEAD, read from the repository files (no process is started)."""
    head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
    if not head.startswith("ref: "):
        return _checked_commit(head)
    ref = head[5:].strip()
    loose = git_dir / ref
    if loose.is_file():
        return _checked_commit(loose.read_text(encoding="utf-8").strip())
    packed = git_dir / "packed-refs"
    if packed.is_file():
        for line in packed.read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return _checked_commit(line.split(" ", 1)[0])
    raise SelectionError(f"the commit of {ref} could not be read")


def _checked_commit(value: str) -> str:
    if len(value) != 40 or any(c not in "0123456789abcdef" for c in value):
        raise SelectionError("the commit hash is not 40 hexadecimal characters")
    return value


def seed_approval_record() -> dict[str, str]:
    return {"approved_by": "owner", "approved_on": SEED_APPROVAL_DATE, "decision": SEED_APPROVAL_DECISION}


def draw_dices_manifest(
    ids: Iterable[str], *, raw_file_sha256: str, seed: int = APPROVED_SEED, code_commit: str | None = None
) -> dict[str, Any]:
    """The DICES-350 record: exactly 100 of the distinct IDs, from the sorted list only."""
    sorted_ids = sorted(set(ids))
    if len(sorted_ids) < MAX_CASES:
        raise SelectionError(f"{len(sorted_ids)} distinct IDs are fewer than the {MAX_CASES} to draw")
    selection = select_cases(sorted_ids, dataset_id=DICES_DATASET, task_type=DICES_TASK_TYPE, seed=seed)
    manifest = build_manifest(
        selection,
        source_kind="id_list",
        source_sha256=sorted_ids_sha256(sorted_ids),
        input_ids=sorted_ids,
        code_commit=code_commit,
        seed_approval=seed_approval_record(),
        context_check_pending=True,
    )
    manifest["raw_file_sha256"] = raw_file_sha256
    return manifest


def sampled_manifest(
    dataset_id: str, sample_path: Path, *, seed: int = APPROVED_SEED, code_commit: str | None = None
) -> dict[str, Any]:
    """The manifest of GoEmotions, Measuring Hate Speech or PrivacyAlign (development items only)."""
    task_type, stratum_field = SAMPLED_DATASETS[dataset_id]
    sample = read_task_sample(sample_path)
    selection = select_cases(sample.task_ids, dataset_id=dataset_id, task_type=task_type, seed=seed)
    order = None
    if stratum_field is not None:
        order = assign_presented_order({k: sample.strata[k] for k in sample.task_ids}, seed=seed)
    return build_manifest(
        selection,
        source_kind="task_sample",
        source_sha256=sample.sha256,
        strata_used=[stratum_field] if stratum_field else [],
        presented_order=order,
        input_ids=sample.task_ids,
        code_commit=code_commit,
        seed_approval=seed_approval_record(),
        context_check_pending=True,
    )


def sampled_manifest_path(dataset_id: str, manifest_dir: Path = MANIFEST_DIR) -> Path:
    return manifest_dir / dataset_id / SAMPLED_DATASETS[dataset_id][0] / "m1.json"


def generate_sampled_manifests(
    sample_dir: Path = SAMPLE_DIR, manifest_dir: Path = MANIFEST_DIR, *, code_commit: str | None = None
) -> dict[str, dict[str, Any]]:
    """Write the three sample-based manifests and return them by dataset ID."""
    result: dict[str, dict[str, Any]] = {}
    for dataset_id in SAMPLED_DATASETS:
        sample_path = sample_dir / dataset_id / "sampling-v1" / "task_sample.json"
        manifest = sampled_manifest(dataset_id, sample_path, code_commit=code_commit)
        target = sampled_manifest_path(dataset_id, manifest_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(target, manifest_bytes(manifest))
        result[dataset_id] = manifest
    return result


def presented_order_counts(manifest: Mapping[str, Any], strata: Mapping[str, str]) -> dict[str, dict[str, int]]:
    """Counts of swapped and original Cases per stratum of a manifest with a presented order."""
    counts: dict[str, dict[str, int]] = {}
    for key, value in manifest["presented_order"].items():
        per = counts.setdefault(strata[key], {SWAPPED: 0, ORIGINAL: 0})
        per[value] += 1
    return dict(sorted(counts.items()))


def draw_dices_sample(
    operational_path: Path = DICES_OPERATIONAL_FILE,
    provenance_path: Path = DICES_PROVENANCE_FILE,
    output_path: Path = DICES_MANIFEST_FILE,
    seed: int = APPROVED_SEED,
    code_commit: str | None = None,
) -> DicesDraw:
    """Draw 100 conversation IDs and write the one DICES-350 record, replacing a file of the same name."""
    ids = read_conversation_ids(operational_path)
    manifest = draw_dices_manifest(
        ids, raw_file_sha256=read_raw_file_sha256(provenance_path), seed=seed, code_commit=code_commit
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(output_path, manifest_bytes(manifest))
    return DicesDraw(len(ids), manifest["selected_count"], output_path)


def main() -> int:
    commit = read_git_commit()
    draw = draw_dices_sample(code_commit=commit)
    first = sha256_file(draw.path)
    draw_dices_sample(code_commit=commit)
    second = sha256_file(draw.path)
    print(f"distinct conversation IDs read: {draw.distinct_ids}")
    print(f"conversation IDs drawn: {draw.drawn}")
    print(f"DICES-350 file SHA-256, first run:  {first}")
    print(f"DICES-350 file SHA-256, second run: {second}")
    print(f"byte-identical: {first == second}")
    for dataset_id, manifest in generate_sampled_manifests(code_commit=commit).items():
        print(f"{dataset_id}: candidates {manifest['candidate_count']}, selected {manifest['selected_count']}, shortfall {manifest['shortfall']['count']}")
        if "presented_order" in manifest:
            strata = read_task_sample(SAMPLE_DIR / dataset_id / "sampling-v1" / "task_sample.json").strata
            print(f"{dataset_id} presented order per stratum: {presented_order_counts(manifest, strata)}")
    return 0 if first == second else 1


if __name__ == "__main__":
    raise SystemExit(main())
