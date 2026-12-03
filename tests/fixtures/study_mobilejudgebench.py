"""Synthetic MobileJudgeBench-shaped fixture (task 18.1; R23.5, R23.12, R23.16, R23.17, R23.25, R23.26).

Every value is invented. No goal, action, reasoning, element text or image comes from the dataset. Trajectory IDs
use the ``<benchmark>/<agent>/<task_id>`` shape of FORMAT.md (section Identifiers) with task names that start with
``Syn``, and every text value starts with ``synthetic``. The image members hold a short marker text, not image data.

The shapes follow FORMAT.md of the source at commit 2170e51c79ba52d8c8d1e0e224c8f7f42b004324:

- ``annotations.csv`` with the ten documented columns in the documented order;
- ``trajectory.json`` with goal, label, steps (index, screenshot path, action, reasoning) and the screenshots list;
- ``ui_elements.json`` with one entry per screenshot, one of them null;
- a UI-TARS trajectory without ``ui_elements.json``, which is therefore not an Eligible_Trajectory;
- an action without x and y (a request the runner could not execute);
- a cross-app task whose app value holds two apps separated by a semicolon.

The Screenshot_Archive fixture is a plain ``.tar`` holding, for each trajectory, its permitted members, one image
member for each extension in ``IMAGE_EXTENSIONS``, members of non-image types, a near-miss name
(``trajectory.json.bak``) and a member of a trajectory that is not sampled. The Metadata_Archive fixture is a
``.tar.gz``. Neither is ever extracted to disk.
"""
from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

DATASET_ID = "mobilejudgebench"
ANNOTATIONS_HEADER: tuple[str, ...] = (
    "trajectory_id", "benchmark", "agent", "task_id", "task_category", "app", "goal", "success", "n_steps",
    "n_screenshots",
)
IMAGE_EXTENSIONS: tuple[str, ...] = (
    "png", "jpg", "jpeg", "webp", "gif", "bmp", "tiff", "heic", "svg",
    "tif", "ico", "avif", "jfif", "heif",
)
NON_IMAGE_EXTENSIONS: tuple[str, ...] = ("txt", "csv", "bin", "md", "xml")
IMAGE_MARKER = b"synthetic image marker"
NON_IMAGE_MARKER = b"synthetic non-image marker"
PERMITTED_NAMES: tuple[str, ...] = ("trajectory.json", "ui_elements.json")

SAMPLED = "android_world/gpt-5-mini/SynClockTask"
CROSS_APP = "spa_bench/llama-3.3-70b/SynCrossTask"
UI_TARS = "a3/ui-tars-72b/SynNoElementsTask"
NOT_SAMPLED = "bmoca/qwen2.5-vl-72b/SynOtherTask"
TRAJECTORIES: tuple[str, ...] = (SAMPLED, CROSS_APP, UI_TARS, NOT_SAMPLED)


def _parts(trajectory_id: str) -> tuple[str, str, str]:
    benchmark, agent, task_id = trajectory_id.split("/")
    return benchmark, agent, task_id


def trajectory_json(trajectory_id: str) -> dict[str, object]:
    """A trajectory.json document of two steps and three screenshots (the last is the final screen)."""
    benchmark, agent, task_id = _parts(trajectory_id)
    cross = trajectory_id == CROSS_APP
    shots = [f"screenshots/step_{i:03d}.png" for i in range(3)]
    return {
        "trajectory_id": trajectory_id,
        "benchmark": benchmark,
        "agent": agent,
        "task_id": task_id,
        "task_category": "cross_app" if cross else "single_app",
        "app": "synthetic_settings;synthetic_clock" if cross else "synthetic_clock",
        "goal": f"synthetic goal of {task_id}",
        "human_success": trajectory_id != NOT_SAMPLED,
        "n_steps": 2,
        "n_screenshots": 3,
        "screenshots": shots,
        "steps": [
            {"step": 0, "screenshot": shots[0], "action": {"type": "click", "index": 1, "x": 10, "y": 20},
             "reasoning": "synthetic reasoning for step 0"},
            {"step": 1, "screenshot": shots[1], "action": {"type": "swipe"},
             "reasoning": "synthetic reasoning for step 1, a request without a direction"},
        ],
    }


def ui_elements_json(trajectory_id: str) -> dict[str, object]:
    """One element list per screenshot; the second entry is null (no element list available)."""
    element = {
        "text": "synthetic element text", "content_description": "synthetic description", "hint_text": "",
        "class_name": "synthetic.Class", "resource_name": "synthetic:id/button", "package_name": "synthetic.app",
        "bbox_pixels": {"x_min": 0, "y_min": 0, "x_max": 20, "y_max": 40},
        "is_clickable": True, "is_long_clickable": False, "is_editable": False, "is_scrollable": False,
        "is_focusable": True, "is_selected": False, "is_checked": False, "is_checkable": False, "is_enabled": True,
    }
    return {"trajectory_id": trajectory_id, "elements": [[element], None, [element]]}


def annotations_rows() -> list[dict[str, str]]:
    rows = []
    for trajectory_id in TRAJECTORIES:
        doc = trajectory_json(trajectory_id)
        rows.append({
            "trajectory_id": trajectory_id, "benchmark": str(doc["benchmark"]), "agent": str(doc["agent"]),
            "task_id": str(doc["task_id"]), "task_category": str(doc["task_category"]), "app": str(doc["app"]),
            "goal": str(doc["goal"]), "success": "1" if doc["human_success"] else "0", "n_steps": "2",
            "n_screenshots": "3",
        })
    return rows


def annotations_csv() -> str:
    """annotations.csv text with LF line ends. No value holds a comma, a quote or a line break."""
    lines = [",".join(ANNOTATIONS_HEADER)]
    lines += [",".join(row[name] for name in ANNOTATIONS_HEADER) for row in annotations_rows()]
    return "\n".join(lines) + "\n"


def member_path(trajectory_id: str, name: str) -> str:
    return f"trajectories/{trajectory_id}/{name}"


def permitted_member_paths(trajectory_ids: tuple[str, ...]) -> dict[str, str]:
    """Exact member path -> trajectory ID, for the permitted members that exist in the fixture."""
    permitted: dict[str, str] = {}
    for trajectory_id in trajectory_ids:
        for name in PERMITTED_NAMES:
            if name == "ui_elements.json" and trajectory_id == UI_TARS:
                continue
            permitted[member_path(trajectory_id, name)] = trajectory_id
    return permitted


def screenshot_archive_members() -> dict[str, bytes]:
    """Every member of the synthetic Screenshot_Archive, in archive order."""
    members: dict[str, bytes] = {}
    for trajectory_id in TRAJECTORIES:
        members[member_path(trajectory_id, "trajectory.json")] = json.dumps(trajectory_json(trajectory_id)).encode()
        if trajectory_id != UI_TARS:
            members[member_path(trajectory_id, "ui_elements.json")] = json.dumps(ui_elements_json(trajectory_id)).encode()
        for index, extension in enumerate(IMAGE_EXTENSIONS):
            members[member_path(trajectory_id, f"screenshots/step_{index:03d}.{extension}")] = IMAGE_MARKER
        for index, extension in enumerate(NON_IMAGE_EXTENSIONS):
            members[member_path(trajectory_id, f"other/member_{index}.{extension}")] = NON_IMAGE_MARKER
        members[member_path(trajectory_id, "trajectory.json.bak")] = NON_IMAGE_MARKER
    return members


def checksums_files_text() -> str:
    """CHECKSUMS_files.sha256-shaped text: ``<sha256>  <path>`` per file. The UI-TARS trajectory lists no ui_elements."""
    import hashlib

    lines = [
        f"{hashlib.sha256(data).hexdigest()}  {path}"
        for path, data in screenshot_archive_members().items()
        if path.endswith(PERMITTED_NAMES) or "/screenshots/" in path
    ]
    return "\n".join(lines) + "\n"


def write_tar(path: Path, members: dict[str, bytes], gzip: bool = False) -> Path:
    """Write a synthetic archive (plain tar, or tar.gz when ``gzip``) holding ``members`` in order."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz" if gzip else "w:") as archive:
        for name, data in members.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    path.write_bytes(buffer.getvalue())
    return path


def metadata_archive_members() -> dict[str, bytes]:
    """The synthetic Metadata_Archive: the index file and two documentation members."""
    return {
        "annotations.csv": annotations_csv().encode(),
        "README.md": b"synthetic readme",
        "FORMAT.md": b"synthetic format notes",
    }
