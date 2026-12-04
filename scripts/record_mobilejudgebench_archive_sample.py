"""Record the sampled MobileJudgeBench archive metadata from the pinned manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.study.docs import (  # noqa: E402
    DatasetRecord,
    PinFile,
    SampledScreenshotArchive,
    SamplingPlan,
    ScopeDecision,
    read_document,
    write_document,
)
from annotation_autopsy.ingest.study.mobilejudgebench import (  # noqa: E402
    DATASET_ID,
    read_eligibility,
    verify_eligibility_sources,
)
from annotation_autopsy.ingest.study.mobilejudgebench_sampling import (  # noqa: E402
    MobileJudgeBenchSamplingError,
    identify_sampled_archives,
    validate_sampling_records,
)
from annotation_autopsy.ingest.study.paths import StudyPaths  # noqa: E402
from annotation_autopsy.ingest.study.pinning import check_pin_file, raw_root  # noqa: E402

PLAN_VERSION = "sampling-v1"
PLAN_FILE = "sampling_plan.json"
SAMPLE_FILE = "task_sample.json"


def build_sampled_archive_records(
    sampled_ids: Sequence[str],
    manifest_archives: Mapping[str, object],
    source_url: str,
    source_date: str,
) -> list[SampledScreenshotArchive]:
    """Build strict Dataset_Record entries from published archive metadata."""
    records = identify_sampled_archives(sampled_ids, manifest_archives, source_url, source_date)
    return [
        SampledScreenshotArchive(
            name=archive.name,
            size=archive.size,
            published_sha256=archive.published_sha256,
            sampled_trajectory_ids=list(archive.sampled_trajectory_ids),
            source_url=archive.source_url,
            source_date=archive.source_date,
            size_open_item=archive.size_open_item,
        )
        for archive in records
    ]


def _sample_ids(path: Path, plan_sha256: str, plan: SamplingPlan) -> list[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("task_sample.json is missing or invalid") from exc
    tasks = payload.get("tasks") if isinstance(payload, dict) else None
    if not isinstance(tasks, list):
        raise ValueError("task_sample.json has no task list")
    if payload.get("plan_sha256") != plan_sha256 or payload.get("seed") != plan.task_sample.seed:
        raise ValueError("task_sample.json does not match the committed Sampling_Plan")
    task_ids = [task.get("task_id") for task in tasks if isinstance(task, dict)]
    if len(task_ids) != len(tasks) or any(type(item_id) is not str for item_id in task_ids):
        raise ValueError("task_sample.json has an invalid task ID list")
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("task_sample.json repeats a task ID")
    return task_ids


def _manifest_entry(pin: PinFile):
    matches = [entry for entry in pin.entries if Path(entry.path).name == "manifest.json"]
    if len(matches) != 1:
        raise ValueError("the approved Pin_File does not name exactly one manifest.json")
    return matches[0]


def _read_manifest(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("the pinned manifest is missing or invalid") from exc
    archives = payload.get("archives") if isinstance(payload, dict) else None
    if not isinstance(archives, dict):
        raise ValueError("the pinned manifest has no archive index")
    return archives


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="record_mobilejudgebench_archive_sample.py", allow_abbrev=False)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    layout = StudyPaths(args.root)
    study_dir = layout.study_dir(DATASET_ID)
    record_path = study_dir / "dataset_record.json"
    try:
        record = read_document(record_path, DatasetRecord)
        scope = read_document(study_dir / "scope_decision.json", ScopeDecision)
        pin = read_document(study_dir / "pin_file.json", PinFile)
        plan_path = layout.plan_version_folder(DATASET_ID, PLAN_VERSION) / PLAN_FILE
        plan_bytes = plan_path.read_bytes()
        plan_sha256 = hashlib.sha256(plan_bytes).hexdigest()
        plan = read_document(plan_path, SamplingPlan)
        validate_sampling_records(scope, plan)
        pin_problems = check_pin_file(pin, scope)
        if pin_problems:
            raise ValueError("the approved Pin_File differs from the Scope_Decision")
        eligibility = read_eligibility(layout.data / "processed" / DATASET_ID / "eligibility.json")
        verify_eligibility_sources(layout, pin, eligibility)
        if eligibility.revision != pin.revision:
            raise ValueError("eligibility.json and the approved Pin_File name different revisions")
        sample_path = layout.samples_version_folder(DATASET_ID, PLAN_VERSION) / SAMPLE_FILE
        sampled_ids = _sample_ids(sample_path, plan_sha256, plan)
        entry = _manifest_entry(pin)
        root = raw_root(layout, DATASET_ID, pin)
        parts = entry.path.split("/")
        if not entry.path or entry.path.startswith("/") or any(part in {"", ".", ".."} for part in parts):
            raise ValueError("the manifest Pin_File path is unsafe")
        manifest_path = root.joinpath(*parts)
        if manifest_path.stat().st_size != entry.size:
            raise ValueError("the pinned manifest size differs")
        from annotation_autopsy.ingest.fileio import sha256_file

        if sha256_file(manifest_path) != entry.sha256:
            raise ValueError("the pinned manifest SHA-256 differs")
        archives = _read_manifest(manifest_path)
        captured_date = pin.capture.captured_at_utc[:10]
        updated_archives = build_sampled_archive_records(sampled_ids, archives, entry.url, captured_date)
        if record.sampled_screenshot_archives is not None:
            if record.sampled_screenshot_archives != updated_archives:
                raise ValueError("Dataset_Record already contains different sampled archive metadata")
            print(f"OK sampled archives: {len(updated_archives)}; size open items: "
                  f"{sum(item.size is None for item in updated_archives)}")
            return 0
        updated = record.model_copy(update={"sampled_screenshot_archives": updated_archives})
        write_document(record_path, updated)
    except Exception as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(f"OK sampled archives: {len(updated_archives)}; size open items: "
          f"{sum(item.size is None for item in updated_archives)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
