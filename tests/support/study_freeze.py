"""A test root that passes the Freeze_Record checks: a placeholder for every missing frozen item, then the freeze."""
from __future__ import annotations

from pathlib import Path

from annotation_autopsy.patterns.freeze import CODE_FOLDERS, create_freeze_record
from freeze_patterns import REQUIRED

PLACEHOLDER = b"# placeholder of a frozen item in a test root\n"


def fill_items(root: Path) -> list[Path]:
    """Write a placeholder for each required frozen item that ``root`` lacks; existing files are kept."""
    wanted = [root / name for name in REQUIRED]
    wanted += [root / folder / "placeholder_module.py" for folder in CODE_FOLDERS if not any((root / folder).rglob("*.py"))]
    written = []
    for path in wanted:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(PLACEHOLDER)
            written.append(path)
    return written


def frozen_root(root: Path) -> Path:
    """Fill ``root`` and write its Freeze_Record."""
    fill_items(root)
    create_freeze_record(root, REQUIRED)
    return root
