"""Start the investigation app on this machine only.

Usage: python scripts/run_app.py [--demo] [--port PORT] [--host 127.0.0.1]

--demo   use the constructed demonstration bundle and a temporary decisions folder seeded with
         copies of the bundle's decision files. Nothing in the repository is written.
Without --demo, decision files are written to data/processed/decisions/ (gitignored).
The app binds to the loopback address only; any other host is refused.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from annotation_autopsy.app.web import create_app  # noqa: E402
from annotation_autopsy.app.web.config import DEFAULT_BUNDLE, AppConfig, demo_config  # noqa: E402

LOOPBACK = ("127.0.0.1", "localhost")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the investigation app on this machine only.")
    parser.add_argument("--demo", action="store_true", help="use a temporary decisions folder seeded from the bundle")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args(argv)
    if args.host not in LOOPBACK:
        parser.error(f"--host must be one of {', '.join(LOOPBACK)}; the app binds to this machine only")
    return args


def seed_demo_decisions(root: Path, target: Path) -> Path:
    """Copy the bundle's decision files into ``target``. The bundle itself is not changed."""
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted((root / DEFAULT_BUNDLE / "decisions").glob("*.decision.json")):
        shutil.copyfile(path, target / path.name)
    return target


def build_config(demo: bool, root: Path = REPO_ROOT, temp_dir: Path | None = None) -> AppConfig:
    if demo:
        folder = seed_demo_decisions(root, (temp_dir or Path(tempfile.mkdtemp(prefix="autopsy-demo-"))) / "decisions")
        return demo_config(root, decisions_dir=folder)
    return demo_config(root)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    app = create_app(build_config(args.demo))
    host = "127.0.0.1" if args.host == "localhost" else args.host
    app.run(host=host, port=args.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
