"""The repository root and the resolved "is under the repository" test (gold-key placement, Req 19.5).

The test resolves symbolic links and compares case-normalised paths, and uses no Git. When a path cannot be
resolved it counts as inside, so the gold key is withheld rather than written by mistake.
"""
from __future__ import annotations

import os
from pathlib import Path

_PACKAGE_PARTS = ("src", "annotation_autopsy", "benchmark", "tools")


def repo_root() -> Path:
    """The repository root, found from this module's own location and checked."""
    here = Path(__file__).resolve().parent
    root = here.parents[len(_PACKAGE_PARTS) - 1]
    if tuple(here.parts[-len(_PACKAGE_PARTS):]) != _PACKAGE_PARTS or not (root / "src" / "annotation_autopsy").is_dir():
        raise RuntimeError("the benchmark package is not inside a repository checkout")
    return root


def _key(path: Path) -> str:
    return os.path.normcase(str(path))


def is_under_repository(path: Path, root: Path | None = None) -> bool:
    """True when ``path``, with links resolved, is the repository root or lies below it; True when unsure."""
    try:
        target = _key(Path(path).resolve())
        base = _key((root if root is not None else repo_root()).resolve())
    except (OSError, RuntimeError):
        return True
    if os.path.splitdrive(target)[0] != os.path.splitdrive(base)[0]:
        return False  # another drive cannot lie under the repository
    try:
        return os.path.commonpath([base, target]) == base
    except ValueError:
        return True
