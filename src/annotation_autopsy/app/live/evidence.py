"""Own-session evidence reader (live-activity-recorder, task 17.1, Requirement 19).

The owner may point ``AA_LIVE_OWN_SESSION_EVIDENCE`` at a JSON file outside the repository. A valid file supplies, for
Focus_Mode and AI_Tool_Mode separately, an ``ActivationRecord`` and a ``ReleaseEvidence`` for the owner's own practice
session. Both are parsed with the unchanged Stage 6 models and are still checked by the unchanged ``activation_problems``
when a mode is switched on, so the real-worker release gate is neither changed nor bypassed.

The reader never raises into a page, never repeats file content, and keeps its result in memory only: nothing is written
to the Live_Store or anywhere else. A file that is not set, missing, unreadable, inside the repository or invalid gives
no evidence for any mode.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from annotation_autopsy.watch.formats import ActivationRecord, ReleaseEvidence, activation_problems

MODES = ("focus_mode", "ai_tool_mode")
MAX_FILE_BYTES = 64 * 1024

EvidencePair = tuple[ActivationRecord, ReleaseEvidence]
ActivationSource = Callable[[str], "tuple[ActivationRecord, ReleaseEvidence | None] | None"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class _ModeEntry(_Strict):
    activation: ActivationRecord
    release_evidence: ReleaseEvidence


class _Modes(_Strict):
    focus_mode: _ModeEntry | None = None
    ai_tool_mode: _ModeEntry | None = None


class OwnSessionEvidenceFile(_Strict):
    scope: Literal["own_session"]
    session_label: str
    modes: _Modes


def _inside(path: Path, repo_root: Path) -> bool:
    try:
        path.resolve().relative_to(repo_root.resolve())
    except ValueError:
        return False
    return True


def _entry_pair(mode: str, entry: _ModeEntry | None) -> EvidencePair | None:
    if entry is None:
        return None
    record, evidence = entry.activation, entry.release_evidence
    if record.mode != mode or evidence.mode != mode or activation_problems(record, evidence):
        return None
    return record, evidence


def read_own_session_evidence(path: Path | None, repo_root: Path) -> dict[str, EvidencePair]:
    """The valid evidence pair of each mode, keyed by mode. Empty when the file is not usable. Never raises."""
    if path is None:
        return {}
    try:
        if _inside(path, repo_root) or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return {}
        parsed = OwnSessionEvidenceFile.model_validate_json(path.read_bytes())
    except (OSError, ValueError, ValidationError):
        return {}
    if not parsed.session_label.strip():
        return {}
    pairs = {mode: _entry_pair(mode, getattr(parsed.modes, mode)) for mode in MODES}
    return {mode: pair for mode, pair in pairs.items() if pair is not None}


def build_activation_source(path: Path | None, repo_root: Path) -> ActivationSource:
    """A source for ``LiveRuntime.activation_source``. A mode without valid evidence yields ``None``.

    The file is read on each lookup, so a corrected file takes effect without a restart and no copy is kept.
    """
    def source(mode: str) -> tuple[ActivationRecord, ReleaseEvidence | None] | None:
        return read_own_session_evidence(path, repo_root).get(mode)

    return source
