"""Start the investigation app on this machine only.

Usage: python scripts/run_app.py [--demo] [--port PORT] [--host 127.0.0.1]

--demo   use the constructed demonstration bundle, a temporary decisions folder seeded with
         copies of the bundle's decision files, and a separate empty temporary protected store for
         demo outcomes, feedback and rule records. Nothing in the repository is written. It also turns on
         the published development summary page, which shows results/engine/dev_metrics.json without the run records.
Without --demo, decision files are written to data/processed/decisions/ (gitignored).
The app binds to the loopback address only; any other host is refused.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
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


class DemoStoreError(RuntimeError):
    """The temporary demo protected store could not be created or did not pass the store checks."""


def create_demo_store(root: Path, parent: Path) -> Path:
    """A new, empty protected store for demo records, inside the temporary demo folder.

    It is checked with the same rules as a real store (outside the repository, under the user's profile, no link,
    writable) and holds no seeded records. It never falls back to another folder.
    """
    from annotation_autopsy.app.results.store import Store, StoreError, store_problems

    store = parent / "protected_store"
    try:
        store.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        raise DemoStoreError(f"the demo protected store cannot be created ({type(error).__name__})") from None
    problems = store_problems(store, root)
    if problems:
        raise DemoStoreError("the demo protected store failed its checks: " + "; ".join(problems))
    try:
        Store(root=store, repo_root=root, actor_ref="0" * 64).check()
    except (StoreError, OSError) as error:
        raise DemoStoreError(f"the demo protected store failed its checks: {error}") from None
    return store


# Results settings read from the environment. AA_PROTECTED_STORE is deliberately not read here.
RESULTS_FOLDERS = ("engine_dev_record_folder", "engine_dev_output_folder", "heldout_record_folder")


def results_settings(environ: "os._Environ[str] | dict[str, str] | None" = None) -> dict[str, object]:
    """Folders from AA_ENGINE_DEV_RECORD_FOLDER, AA_ENGINE_DEV_OUTPUT_FOLDER and AA_HELDOUT_RECORD_FOLDER, and the
    engine-v1 commit from AA_ENGINE_V1_COMMIT.

    An unset or empty variable is left out, so its page stays pending or incomplete. The values are only read; every
    check of the Engine_Dev_Page and the Heldout_Page still runs before any figure is shown.
    """
    from annotation_autopsy.app.results.config import ENV_ENGINE_V1_COMMIT, ENV_FOLDERS

    env = os.environ if environ is None else environ
    settings: dict[str, object] = {name: Path(env[ENV_FOLDERS[name]]) for name in RESULTS_FOLDERS if env.get(ENV_FOLDERS[name])}
    if env.get(ENV_ENGINE_V1_COMMIT):
        settings["engine_v1_commit"] = env[ENV_ENGINE_V1_COMMIT]
    return settings


def build_config(demo: bool, root: Path = REPO_ROOT, temp_dir: Path | None = None,
                 environ: "dict[str, str] | None" = None) -> AppConfig:
    if demo:
        base = temp_dir or Path(tempfile.mkdtemp(prefix="autopsy-demo-"))
        folder = seed_demo_decisions(root, base / "decisions")
        config = demo_config(root, decisions_dir=folder, protected_store=create_demo_store(root, base))
    else:
        config = demo_config(root)
    settings = results_settings(environ)
    if settings and config.results is not None:  # the protected store and every other results setting stay as they are
        config = dataclasses.replace(config, results=dataclasses.replace(config.results, **settings))
    if demo and config.results is not None:  # the summary-only Engine dev page exists only in the demo
        config = dataclasses.replace(config, results=dataclasses.replace(config.results, engine_dev_published_summary=True))
    return config


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        config = build_config(args.demo)
    except DemoStoreError as error:
        print(f"ERROR {error}. Nothing was started.", file=sys.stderr)
        return 1
    app = create_app(config)
    host = "127.0.0.1" if args.host == "localhost" else args.host
    app.run(host=host, port=args.port, debug=False, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
