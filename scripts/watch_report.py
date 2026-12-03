"""Generate the Stage 6 annotator watch report, offline (stage 6 task 9).

The salt comes from ``--salt-file PATH`` (a file outside the repository) or, when that option is absent, from the
environment variable ``WATCH_REPORT_SALT`` supplied to this process. Without a salt of at least 32 characters, or with
a salt file inside the repository, the script refuses with exit code 3 and writes nothing. The salt is never printed,
logged or written. Any salt works: only the references in the output depend on it. ``--salt-version`` (default
``v1``) names the reference set.

Writes only ``results/watch_report/`` (report, readable summary, constructed observations and manifest). Uses no
network, no model and no credentials, and prints counts only.

Exit codes: 0 written; 2 an input or record check failed (nothing written); 3 refused (salt).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.watch.coverage import CoverageError  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from annotation_autopsy.watch.formats import FormatError, plain_issues  # noqa: E402
from annotation_autopsy.watch.identity import References, Salt, SaltError  # noqa: E402
from annotation_autopsy.watch.input import InputError  # noqa: E402
from annotation_autopsy.watch.observations import ObservationError  # noqa: E402
from annotation_autopsy.watch.report import generate, write_outputs  # noqa: E402

ENV_NAME = "WATCH_REPORT_SALT"


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def read_salt(salt_file: Path | None, roots: Sequence[Path]) -> Salt:
    """The salt from the file or the environment. Errors name the option or variable only."""
    if salt_file is not None:
        if any(_inside(salt_file, root) for root in roots):
            raise SaltError("--salt-file is inside the repository")
        try:
            value = salt_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            raise SaltError("--salt-file cannot be read") from None
        try:
            return Salt(value)
        except SaltError:
            raise SaltError("--salt-file holds a salt shorter than 32 characters") from None
    value = os.environ.get(ENV_NAME)
    if not value:
        raise SaltError(f"no salt: give --salt-file or set {ENV_NAME} for this process")
    try:
        return Salt(value)
    except SaltError:
        raise SaltError(f"{ENV_NAME} holds a salt shorter than 32 characters") from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="watch_report.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--salt-file", type=Path)
    parser.add_argument("--salt-version", default="v1")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    root = args.root.resolve()
    try:
        refs = References(read_salt(args.salt_file, [REPO_ROOT, root]), args.salt_version)
    except SaltError as error:
        print(f"REFUSED {error}", file=sys.stderr)
        return 3
    try:
        files = generate(root, refs)
    except ValidationError as error:  # never echo a value: field paths and error types only
        print(f"FAILED record check: {'; '.join(plain_issues(error))}; nothing written", file=sys.stderr)
        return 2
    except (InputError, CoverageError, FormatError, ObservationError, ValueError) as error:
        print(f"FAILED {type(error).__name__}: {error}; nothing written", file=sys.stderr)
        return 2
    write_outputs(root, files)
    print(f"wrote {len(files)} files to results/watch_report/ (salt version {refs.salt_version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
