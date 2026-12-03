"""Execution modes, the input-path checks of Requirement 12, Run_IDs and run folders (Requirement 13).

Every check here works on resolved paths and never opens, hashes or lists an input until the checks of its mode pass.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path

from annotation_autopsy.engine.config import GitState, freeze_problems

DEV_INPUT = Path("benchmark/dev/case_input.json")
SPLIT_HASHES = Path("benchmark/split_hashes.md")
CASE_INPUT_NAME = "case_input.json"
_ROW = re.compile(r"^\| (dev|heldout) \| ([0-9]+) \| ([0-9a-f]{64}) \| ([0-9a-f]{64}) \| ([0-9]{4}-[0-9]{2}-[0-9]{2}) \|$")


class Mode(StrEnum):
    DEV = "dev"
    HELDOUT = "heldout"
    APP_IMPORT = "app_import"


class ModeRefused(ValueError):
    """The mode or path checks refuse the run before any input is opened."""


@dataclass(frozen=True)
class RunPaths:
    input: Path
    output: Path
    cache: Path
    record: Path
    heldout_root: Path | None = None


def _inside(child: Path, parent: Path) -> bool:
    child, parent = child.resolve(), parent.resolve()
    return child == parent or parent in child.parents


def split_row(root: Path, split: str, read: Callable[[Path], bytes]) -> tuple[str, str]:
    """The case_input.json SHA-256 and the seal date of a split's row in benchmark/split_hashes.md."""
    try:
        text = read(root / SPLIT_HASHES).decode("utf-8")
    except OSError:
        raise ModeRefused(f"{SPLIT_HASHES.as_posix()} cannot be read; the {split} split is not sealed") from None
    rows = [m for m in (_ROW.match(line) for line in text.splitlines()) if m and m.group(1) == split]
    if len(rows) != 1:
        raise ModeRefused(f"{SPLIT_HASHES.as_posix()} holds no single {split} row; the split is not sealed")
    return rows[0].group(3), rows[0].group(5)


def split_hash(root: Path, split: str, read: Callable[[Path], bytes]) -> str:
    return split_row(root, split, read)[0]


def check_paths(mode: Mode, root: Path, paths: RunPaths, git: GitState, current_config_raw: bytes,
                completed_run_exists: Callable[[Path], bool]) -> None:
    """The path and freeze checks of the mode, in the order of Requirement 12. Opens no input."""
    root = root.resolve()
    if mode is Mode.DEV:
        if paths.heldout_root is not None:
            raise ModeRefused("dev mode takes no --heldout-root")
        if paths.input.resolve() != (root / DEV_INPUT).resolve():
            raise ModeRefused(f"dev mode accepts only {DEV_INPUT.as_posix()}")
        return
    if mode is Mode.HELDOUT:
        problems = freeze_problems(git, current_config_raw)
        if problems:
            raise ModeRefused(problems[0])
        held = paths.heldout_root
        if held is None or not held.is_dir() or _inside(held, root):
            raise ModeRefused("held-out mode needs a --heldout-root that exists outside the repository")
        if not _inside(paths.input, held) or paths.input.resolve().name != CASE_INPUT_NAME:
            raise ModeRefused(f"the held-out input must resolve inside the held-out root to its {CASE_INPUT_NAME}")
        for name, folder in (("output", paths.output), ("cache", paths.cache), ("record", paths.record)):
            if not _inside(folder, held) or _inside(folder, root):
                raise ModeRefused(f"the {name} folder must resolve inside the held-out root and outside the repository")
        if completed_run_exists(paths.record):
            raise ModeRefused("this configuration already has a complete held-out Run_Record")
        return
    if paths.input.resolve().name == CASE_INPUT_NAME or _inside(paths.input, root / "benchmark"):
        raise ModeRefused("app_import mode refuses a Case_Input_File")


def open_checked_input(mode: Mode, root: Path, paths: RunPaths, read: Callable[[Path], bytes]) -> bytes:
    """The input bytes, opened only after check_paths passed, with the split hash checked for dev and held-out."""
    data = read(paths.input)
    if mode in (Mode.DEV, Mode.HELDOUT):
        expected = split_hash(root.resolve(), mode.value, read)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ModeRefused(f"the input differs from the sealed {mode.value} row of {SPLIT_HASHES.as_posix()}")
    return data


def run_id(mode: Mode, configuration: str, configuration_hash: str, now: datetime | None = None,
           random_hex: Callable[[], str] = lambda: secrets.token_hex(4)) -> str:
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return f"{mode.value}-{configuration}-{moment.strftime('%Y%m%dT%H%M%S%fZ')}-{configuration_hash[:12]}-{random_hex()}"


def create_run_folders(paths: RunPaths, run: str) -> tuple[Path, Path]:
    """The new output and record folders of a run, each created with a create that fails if it exists; refused, with
    nothing left behind, if either already exists."""
    targets = [paths.output / run, paths.record / run]
    if any(t.exists() for t in targets):
        raise ModeRefused(f"a folder of Run_ID {run} already exists; nothing was written")
    made: list[Path] = []
    try:
        for target in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.mkdir(exist_ok=False)
            made.append(target)
    except FileExistsError:
        for folder in made:
            folder.rmdir()
        raise ModeRefused(f"a folder of Run_ID {run} already exists; nothing was written") from None
    paths.cache.mkdir(parents=True, exist_ok=True)
    return targets[0], targets[1]


def checked_input(mode: Mode, root: Path, paths: RunPaths, git: GitState, current_config_raw: bytes,
                  completed_run_exists: Callable[[Path], bool], read: Callable[[Path], bytes]) -> bytes:
    """All checks of the mode, then the input bytes. ``read`` is never called before the path and freeze checks pass."""
    check_paths(mode, root, paths, git, current_config_raw, completed_run_exists)
    return open_checked_input(mode, root, paths, read)
