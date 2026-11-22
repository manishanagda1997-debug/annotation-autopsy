"""Property 25: route and worker-ID files (task 8.7).

The route is the Committed_ID_Route only when every condition is present and recorded, otherwise
the Hash_Only_Route. Under Hash_Only no worker ID is in a committed file. A Permitted_Worker_ID_File
holds only its defined fields and no email-like text. The committed tree here is a fixture tree:
everything outside ``data/processed/`` (which is gitignored) counts as committed.

**Validates: Requirements 2.17, 2.18, 14.10, 14.12, 14.13, 14.16, 14.19**
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.generation import GenerationSpec, route_from_record, run_generation
from annotation_autopsy.ingest.study.licence import decide_route
from annotation_autopsy.ingest.study.paths import StudyPaths
from tests.fixtures import study_synthetic as fx

DS = "ds1"
REV = "a" * 40
PLAN_FILE = f"data/study_datasets/{DS}/plans/sampling-v1/sampling_plan.json"
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PERMITTED_NAMES = frozenset({"worker_sample.json", "worker_counts.json", "worker_split.json", "dices350_cohorts.json"})
PERMITTED_METADATA = frozenset({"dataset_id", "method", "seed", "plan_version", "plan_sha256", "counts", "rows"})
PERMITTED_ROW_FIELDS = frozenset({"worker_id", "group", "task_count"})
WORKER_IDS = ("wk-001", "wk-002", "wk-003")


def _record(basis: bool, status: str, redistribution: bool | None, approval: str, classification: str, justified: bool,
            declared: str = "committed") -> Any:
    entry = fx.licence_entry_data(status=status, permits_redistribution=redistribution)
    approvals: dict[str, Any] | None = {
        "full": {"by": "owner", "date": "d", "acknowledges_ids_not_anonymous": True, "acknowledges_stable_ids_link_records": True},
        "partial": {"by": "owner", "date": "d", "acknowledges_ids_not_anonymous": True},
        "none": None,
    }[approval]
    if basis:
        worker = fx.worker_id_basis_data(
            route=declared, owner_approval=approvals, id_classification=classification,
            committed_route_justification="specific reason" if justified else None,
        )
    else:
        worker = fx.group_level_basis_data()
    return fx.dataset_record(licence_entries=[entry], worker_id_basis=worker)


def _all_conditions(basis: bool, status: str, redistribution: bool | None, approval: str, classification: str, justified: bool) -> bool:
    return (
        basis and status == "confirmed" and redistribution is True and approval == "full"
        and classification in ("pseudonymous", "non_identifying") and justified
    )


# Feature: study-datasets-collection, Property 25: Route and worker-ID files
@given(
    basis=st.booleans(),
    status=st.sampled_from(("confirmed", "unconfirmed", "blocked")),
    redistribution=st.sampled_from((True, False, None)),
    approval=st.sampled_from(("full", "partial", "none")),
    classification=st.sampled_from(("pseudonymous", "non_identifying", "identifying", "unknown")),
    justified=st.booleans(),
    declared=st.sampled_from(("committed", "hash_only")),
)
def test_property_route_is_committed_only_when_every_condition_is_recorded(
    basis: bool, status: str, redistribution: bool | None, approval: str, classification: str, justified: bool, declared: str
) -> None:
    try:
        record = _record(basis, status, redistribution, approval, classification, justified, declared)
    except ValueError:
        return  # a combination the document model itself rejects never reaches the route decision
    expected_committed = declared == "committed" and _all_conditions(basis, status, redistribution, approval, classification, justified)
    assert decide_route(record) == ("committed" if expected_committed else "hash_only")
    if basis:
        assert route_from_record(record) == decide_route(record)


def test_only_the_complete_record_is_committed() -> None:
    assert decide_route(_record(True, "confirmed", True, "full", "pseudonymous", True)) == "committed"
    assert decide_route(_record(True, "confirmed", True, "full", "pseudonymous", True, "hash_only")) == "hash_only"


# --- committed-tree check on a fixture tree (R14.16) ---------------------------------------------


def _is_committed(root: Path, path: Path) -> bool:
    return not path.relative_to(root).as_posix().startswith("data/processed/")


def _row_problems(rows: Any) -> list[str]:
    if not isinstance(rows, list):
        return ["rows is not a list"]
    problems: list[str] = []
    for row in rows:
        extra = set(row) - PERMITTED_ROW_FIELDS if isinstance(row, dict) else {"<not an object>"}
        if extra:
            problems.append(f"row fields not permitted: {sorted(extra)}")
    return problems


def permitted_file_problems(path: Path) -> list[str]:
    """A Permitted_Worker_ID_File holds only its defined fields and no email-like text."""
    text = path.read_text(encoding="utf-8")
    problems = [f"{path.name}: email-like text"] if EMAIL_RE.search(text) else []
    payload = json.loads(text)
    if path.name == "dices350_cohorts.json":
        return problems
    extra = set(payload) - PERMITTED_METADATA
    if extra:
        problems.append(f"{path.name}: fields not permitted: {sorted(extra)}")
    problems.extend(f"{path.name}: {p}" for p in _row_problems(payload.get("rows", [])))
    return problems


def committed_tree_problems(root: Path, worker_ids: tuple[str, ...]) -> list[str]:
    problems: list[str] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file() and _is_committed(root, p)):
        name = path.relative_to(root).as_posix()
        if path.name in PERMITTED_NAMES:
            problems.extend(permitted_file_problems(path))
            continue
        text = path.read_text(encoding="utf-8")
        problems.extend(f"{name}: holds worker ID {w}" for w in worker_ids if w in text)
    return problems


def _worker_files() -> dict[str, bytes]:
    rows = [{"worker_id": w, "group": "low", "task_count": 3} for w in WORKER_IDS]
    body = {"dataset_id": DS, "method": "test", "seed": 7, "plan_version": "sampling-v1", "plan_sha256": "b" * 64, "rows": rows}
    data = (json.dumps(body) + "\n").encode("utf-8")
    return {"worker_sample.json": data, "worker_counts.json": data}


def _git(args: Any) -> str:
    return REV + "\n" if args[0] == "rev-parse" else ""


def _now() -> datetime:
    return datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def _run(root: Path, route: str, files: dict[str, bytes]) -> None:
    spec = GenerationSpec("worker_file", DS, "sampling-v1", PLAN_FILE, "b" * 64, 7, route)  # type: ignore[arg-type]
    run_generation(StudyPaths(root), spec, _git, _now, lambda: files)


def test_hash_only_run_commits_no_worker_id(tmp_path: Path) -> None:
    _run(tmp_path, "hash_only", _worker_files())
    processed = tmp_path / "data/processed" / DS / "sampling-v1"
    assert sorted(p.name for p in processed.iterdir()) == ["worker_counts.json", "worker_sample.json"]
    committed = [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file() and _is_committed(tmp_path, p)]
    assert committed == [f"data/study_datasets/{DS}/plans/sampling-v1/hash_record.json"]
    assert committed_tree_problems(tmp_path, WORKER_IDS) == []


def test_committed_route_writes_permitted_files_that_pass_the_field_check(tmp_path: Path) -> None:
    _run(tmp_path, "committed", _worker_files())
    assert (tmp_path / "data/samples" / DS / "sampling-v1" / "worker_sample.json").is_file()
    assert committed_tree_problems(tmp_path, WORKER_IDS) == []


def test_worker_id_in_a_non_permitted_committed_file_is_flagged(tmp_path: Path) -> None:
    _run(tmp_path, "hash_only", _worker_files())
    sample = tmp_path / "data/samples" / DS / "sampling-v1" / "task_sample.json"
    sample.parent.mkdir(parents=True)
    sample.write_text(json.dumps({"tasks": ["t1"], "note": "from wk-002"}), encoding="utf-8")
    assert any("wk-002" in p and "task_sample.json" in p for p in committed_tree_problems(tmp_path, WORKER_IDS))


def test_worker_id_in_a_processed_file_is_not_a_committed_problem(tmp_path: Path) -> None:
    _run(tmp_path, "hash_only", _worker_files())
    assert any("wk-001" in p.read_text(encoding="utf-8") for p in (tmp_path / "data/processed").rglob("*.json"))
    assert committed_tree_problems(tmp_path, WORKER_IDS) == []


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ({"dataset_id": DS, "rows": [{"worker_id": "wk-001", "group": "low", "task_count": 1, "label": "yes"}]}, "label"),
        ({"dataset_id": DS, "rows": [{"worker_id": "wk-001", "group": "low", "task_count": 1, "duration_ms": 5}]}, "duration_ms"),
        ({"dataset_id": DS, "rows": [], "reason": "text"}, "reason"),
        ({"dataset_id": DS, "rows": [{"worker_id": "a.b@example.org", "group": "low", "task_count": 1}]}, "email-like"),
    ],
)
def test_permitted_file_with_other_fields_or_email_is_flagged(tmp_path: Path, body: dict[str, Any], fragment: str) -> None:
    path = tmp_path / "data/samples" / DS / "sampling-v1" / "worker_sample.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(body), encoding="utf-8")
    assert any(fragment in p for p in committed_tree_problems(tmp_path, ()))
