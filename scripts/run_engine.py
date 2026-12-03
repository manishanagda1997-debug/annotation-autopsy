"""Run the Stage 9 investigation engine once for one configuration (stage 9 task 6; Requirements 1, 8 and 12).

``--mode dev`` takes only ``benchmark/dev/case_input.json``; ``--mode heldout`` needs the ``engine-v1`` tag, a clean tree, the
frozen configuration hash and a ``--heldout-root`` outside the repository holding the input and every folder. The mode and
path checks run before any input is opened. Writes dossiers, per-case records, per-call records and the Run_Record only into
new folders named by the Run_ID under the given folders. Prints counts, outcomes, costs and times only; never conversation
text, QC reasons or model text. The key is read only from the environment variable that ``providers.json`` names, and the
network module is imported only for a run that passed every check. Prices come from ``data/engine/prices.json``, in the
Stage 4 price record format.

Exit codes: 0 complete; 2 invalid arguments or input; 3 refused by a mode, path, freeze or guideline check; 5 stopped by a
budget gate, a limit stop or a provider wait.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.engine.config import ENGINE_PRICES_PATH, ConfigError, LocalGit, load_configurations  # noqa: E402
from annotation_autopsy.engine.guideline import GuidelineError  # noqa: E402
from annotation_autopsy.engine.judge import RunStopped  # noqa: E402
from annotation_autopsy.engine.modes import Mode, ModeRefused, RunPaths  # noqa: E402
from annotation_autopsy.engine.relations import RelationsError  # noqa: E402
from annotation_autopsy.engine.run import RunDeps, run_engine  # noqa: E402
from annotation_autopsy.model_answers.budget import Ledger  # noqa: E402
from annotation_autopsy.model_answers.config import PriceRecord  # noqa: E402
from annotation_autopsy.model_answers.gates import LEDGER_PATH  # noqa: E402
from annotation_autopsy.model_answers.providers.registry import default_registry  # noqa: E402

PROVIDERS = Path("data/model_answers/providers.json")


def _transport():  # noqa: ANN202
    """The one place that loads the network module."""
    from model_transport import send

    return send


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_engine.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--mode", required=True, choices=[m.value for m in Mode])
    parser.add_argument("--configuration", required=True, choices=["external", "local"])
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-folder", type=Path, required=True)
    parser.add_argument("--cache-folder", type=Path, required=True)
    parser.add_argument("--record-folder", type=Path, required=True)
    parser.add_argument("--heldout-root", type=Path)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    root: Path = args.root.resolve()
    paths = RunPaths(args.input, args.output_folder, args.cache_folder, args.record_folder, args.heldout_root)
    try:
        configs = load_configurations(root)
        configuration = configs.get(args.configuration)
        prices = json.loads((root / ENGINE_PRICES_PATH).read_text(encoding="utf-8"))["prices"]
        price = next(PriceRecord.model_validate(p) for p in prices
                     if p["provider"] == configuration.provider and p["model_id"] == configuration.model_id)
        key = ""
        provider = default_registry().get(configuration.provider)
        if not getattr(provider, "local", False):
            variable = {e["provider"]: e["key_env"] for e in json.loads((root / PROVIDERS).read_text(encoding="utf-8"))["providers"]}[configuration.provider]
            key = os.environ.get(variable, "")
            if not key.strip():
                print(f"REFUSED environment variable {variable} is not set", file=sys.stderr)
                return 3
        git = LocalGit(root)
        deps = RunDeps(git=git, provider=provider, transport=_LazyTransport(), api_key=key, ledger=Ledger(root / LEDGER_PATH),
                       price=price, commit=git.head_commit())
        run = run_engine(Mode(args.mode), root, paths, args.configuration, deps, print)
    except StopIteration:
        print("REFUSED no price record for the configured provider and model", file=sys.stderr)
        return 2
    except (ModeRefused, GuidelineError, RelationsError, ConfigError) as error:
        print(f"REFUSED {error}", file=sys.stderr)
        return 3
    except RunStopped as stop:
        print(f"STOPPED {stop}", file=sys.stderr)
        return 5
    return 0 if run.complete else 5


class _LazyTransport:
    """Imports the network module on the first request only, after every check has passed."""

    def __init__(self) -> None:
        self._send = None

    def __call__(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN204
        if self._send is None:
            self._send = _transport()
        return self._send(*args, **kwargs)


if __name__ == "__main__":
    sys.exit(main())
