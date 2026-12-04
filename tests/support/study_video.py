"""Helpers of the Video_Test tests (study tasks 26.2 to 26.5): the committed plan as a dictionary and test roots."""
from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path
from typing import Any

from annotation_autopsy.simulation.video import VideoTestPlan

ROOT = Path(__file__).resolve().parents[2]
PLAN_FILE = ROOT / "data" / "simulated" / "plans" / "video_test_plan_v1.json"


def plan_dict() -> dict[str, Any]:
    """A fresh copy of the committed plan as a dictionary."""
    return copy.deepcopy(json.loads(PLAN_FILE.read_text(encoding="utf-8")))


def plan_from(data: dict[str, Any]) -> VideoTestPlan:
    """Validate a plan dictionary."""
    return VideoTestPlan.model_validate(data)


def committed_plan() -> VideoTestPlan:
    """The committed plan, validated."""
    return plan_from(plan_dict())


def plan_root(tmp_path: Path, name: str, data: dict[str, Any] | None = None) -> Path:
    """A temporary repository root that holds a plan file: the committed one, or ``data`` written as JSON."""
    root = tmp_path / name
    folder = root / "data" / "simulated" / "plans"
    folder.mkdir(parents=True)
    if data is None:
        shutil.copy(PLAN_FILE, folder / PLAN_FILE.name)
    else:
        (folder / PLAN_FILE.name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return root


def files_under(root: Path) -> dict[str, bytes]:
    """Every file below ``root`` as relative POSIX path to bytes."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}
