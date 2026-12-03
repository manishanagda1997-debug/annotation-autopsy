"""Constructed Stage 6 observation examples. Every value is invented; no event is observed from any person."""

from __future__ import annotations

import hashlib
import json

from annotation_autopsy.watch.formats import ActivationRecord, ReleaseEvidence, ServiceList, TaskSwitches
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.observations import FocusNotification, ProjectModes

REFS = References(Salt("made-up-test-salt-oooooooooooooooooooooooooooo"), "v1")
T = "2026-12-04T10:00:00Z"
OWNER, PROJECT, EVIDENCE = "1" * 64, "2" * 64, "3" * 64
ENTRIES = [{"service_id": "constructed-service-a", "domain": "service-a.example", "disclosed_at": T},
           {"service_id": "constructed-service-b", "domain": "service-b.example", "disclosed_at": T}]


def service_list() -> ServiceList:
    sha = hashlib.sha256(json.dumps(ENTRIES, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return ServiceList(format_id="annotation-autopsy-watch-service-list", format_version="1.0", list_version="w49",
                       published_at=T, list_sha256=sha, entries=ENTRIES)


def evidence(mode: str) -> ReleaseEvidence:
    from tests.watch.test_formats import release
    return ReleaseEvidence.model_validate(release(mode=mode, release_evidence_ref=EVIDENCE, project_ref=PROJECT))


def activation(mode: str) -> ActivationRecord:
    return ActivationRecord(format_id="annotation-autopsy-watch-activation", format_version="1.0", project_ref=PROJECT,
                            mode=mode, activating_owner_ref=OWNER, activated_at=T, notice_version="n1",
                            release_evidence_ref=EVIDENCE)


def both_modes() -> ProjectModes:
    modes = ProjectModes()
    modes.enable(activation("focus_mode"), evidence("focus_mode"))
    modes.enable(activation("ai_tool_mode"), evidence("ai_tool_mode"))
    return modes


def switches(task: str, ai: str = "unknown", paste: str = "unknown", editor: str = "unknown") -> TaskSwitches:
    return TaskSwitches(format_id="annotation-autopsy-watch-task-switches", format_version="1.0",
                        task_ref=REFS.ref("task", task), ai_tools_part_of_task=ai, copy_paste_expected=paste,
                        outside_editor_allowed=editor)


def focus(example: str = "f1", task: str | None = "task-1", signal: str = "document_hidden", complete: bool = True,
          end: str = "2026-12-04T10:00:30Z", ms: int = 30000) -> FocusNotification:
    return FocusNotification(example, task, signal, T, end, ms, complete)


def service(example: str = "s1", task: str | None = "task-1", service_id: str = "constructed-service-a", **over: object) -> dict:
    sl = service_list()
    event = {"example_id": example, "task_id": task, "service_id": service_id, "observed_at": T, "duration_ms": 4000,
             "list_version": sl.list_version, "list_sha256": sl.list_sha256}
    event.update(over)
    return event


def paste(example: str = "p1", task: str | None = "task-1", before: int = 120, after: int = 480) -> dict:
    return {"example_id": example, "task_id": task, "observed_at": T, "character_count_before": before,
            "character_count_after": after}
