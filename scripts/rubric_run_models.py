"""Estimate or run the Stage 8B model evaluations under the frozen Model_Protocol (rubric-evaluation task 7; Requirements 6 and 7).

Estimate is the default: it checks ``model_protocol_v1.json`` against the Guideline, the plan file, the Items_File,
the system text, the Prompt_Wrapper and the answer schema, then prints for each model the recorded prices, the
spend for one attempt per Item and the maximum spend with the one retry, with the project spend from the Stage 4
ledger and whether the gates of Requirement 7 hold. It sends nothing and needs no key.

``--live --model NAME`` runs one model. Before the first request it needs the Model_Protocol committed and
unchanged, the gates to hold for the maximum spend of every model still to run, the key in the environment
variable that ``providers.json`` names for the provider, and the owner to type the model name at the prompt after
the prices, the estimate and the maximum are shown. Raw requests and responses go to the git-ignored
``data/processed/model_runs/<run_id>/``; the run summary, with counts, categories, cost and request times and no
model text, goes to ``data/rubric_eval/runs/<run_id>.json``. A run whose summary exists is refused. A run stopped
by a gate or a provider limit continues when started again: stored attempts are reused, never sent again or
overwritten. The wait between requests is the ``pause_s`` of the model in the Model_Protocol; a 429 is retried once, only
after the stated Retry-After (waiting at least 30 seconds); a 429 without a usable Retry-After, one above 300 seconds, a
quota or an unclassified 429 stops the run.

The key is read from the environment only and never printed. The network module is imported only in a live run
that passed every check.

Exit codes: 0 ok; 2 a missing or invalid input; 3 refused by a check, a gate, a missing key or the owner; 5 stopped
by a budget gate during the run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.fileio import write_bytes_atomic  # noqa: E402
from annotation_autopsy.model_answers.budget import Ledger  # noqa: E402
from annotation_autopsy.model_answers.config import HARD_CAP_USD  # noqa: E402
from annotation_autopsy.model_answers.gates import LEDGER_PATH  # noqa: E402
from annotation_autopsy.model_answers.providers.base import Transport  # noqa: E402
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry, default_registry  # noqa: E402
from annotation_autopsy.rubric_eval.commitment import git_committed  # noqa: E402
from annotation_autopsy.rubric_eval.guideline import GuidelineError, read_guideline, read_plan  # noqa: E402
from annotation_autopsy.rubric_eval.items import ItemsFile  # noqa: E402
from annotation_autopsy.rubric_eval.protocol import ModelProtocol, protocol_problems  # noqa: E402
from annotation_autopsy.rubric_eval.runner import (  # noqa: E402
    STAGE9_RESERVE_USD,
    STUDY_CEILING_USD,
    RunContext,
    RunRefused,
    amended_final,
    estimate,
    run_id,
    run_model,
    study_spent,
)

EXIT_OK, EXIT_INVALID, EXIT_REFUSED, EXIT_BUDGET = 0, 2, 3, 5
STUDY_DIR = Path("data/rubric_eval")
PROTOCOL = STUDY_DIR / "model_protocol_v1.json"
PLAN = STUDY_DIR / "plan_v1.json"
ITEMS = STUDY_DIR / "items_v1.json"
SUMMARIES = STUDY_DIR / "runs"
RAW = Path("data/processed/model_runs")
PROVIDERS = Path("data/model_answers/providers.json")


class Stop(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(root: Path) -> tuple[ModelProtocol, str, ItemsFile]:
    try:
        plan = read_plan(root / PLAN)
        guideline = read_guideline(root / plan.guideline_path, plan.guideline_sha256)
        items = ItemsFile.model_validate_json((root / ITEMS).read_bytes(), strict=True)
        protocol = ModelProtocol.model_validate_json((root / PROTOCOL).read_bytes(), strict=True)
    except (OSError, ValueError, GuidelineError) as error:
        raise Stop(EXIT_INVALID, f"input cannot be read: {type(error).__name__}: {str(error).splitlines()[0]}") from None
    problems = protocol_problems(protocol, plan.guideline_sha256, _sha(root / ITEMS))
    if problems:
        raise Stop(EXIT_REFUSED, "; ".join(problems))
    return protocol, guideline, items


def _pending_maximum(root: Path, protocol: ModelProtocol, guideline: str, items: ItemsFile) -> dict[str, dict[str, float]]:
    return {m.name: estimate(m, items.items, guideline) for m in protocol.models if not (root / SUMMARIES / f"{run_id(m)}.json").exists()}


def _gate_lines(ledger: Ledger, pending_max: float) -> tuple[list[str], list[str]]:
    spent, project = study_spent(ledger), ledger.usage().total_usd
    lines = [f"study spend so far: {spent:.6f} USD of the {STUDY_CEILING_USD:.2f} USD ceiling",
             f"project spend so far: {project:.6f} USD of the {HARD_CAP_USD:.2f} USD cap",
             f"maximum spend of the models still to run: {pending_max:.6f} USD"]
    problems = []
    if spent + pending_max > STUDY_CEILING_USD + 1e-9:
        problems.append(f"the maximum would pass the study ceiling of {STUDY_CEILING_USD:.2f} USD")
    if project + pending_max > HARD_CAP_USD - STAGE9_RESERVE_USD + 1e-9:
        problems.append(f"the maximum would leave less than {STAGE9_RESERVE_USD:.2f} USD for Stage 9")
    return lines, problems


def _show(protocol: ModelProtocol, pending: Mapping[str, dict[str, float]], out: Callable[[str], None]) -> None:
    for m in protocol.models:
        prices = f"{m.input_usd_per_million_tokens} / {m.output_usd_per_million_tokens} USD per million input / output tokens"
        state = "to run" if m.name in pending else "summary exists"
        figures = pending.get(m.name)
        spend = f"one attempt {figures['one_attempt_usd']:.6f} USD, maximum {figures['maximum_usd']:.6f} USD" if figures else "-"
        out(f"{m.name}: {m.provider} {m.model_id}, {'paid' if m.paid else 'unpaid tier'}, {prices} "
            f"(checked {m.price_checked_on}); {spend}; pause {m.pause_s:g} s; {state}")


def _key(root: Path, provider: str, environ: Mapping[str, str]) -> str:
    entries = json.loads((root / PROVIDERS).read_text(encoding="utf-8"))["providers"]
    variable = {e["provider"]: e["key_env"] for e in entries}.get(provider)
    if variable is None:
        raise Stop(EXIT_REFUSED, f"providers.json names no key variable for {provider}")
    value = environ.get(variable, "")
    if not value.strip():
        raise Stop(EXIT_REFUSED, f"environment variable {variable} is not set")
    return value


def _real_transport() -> Transport:
    """The one place that loads the network module. Only a live run that passed every check gets here."""
    from model_transport import send

    return send


def run(argv: Sequence[str], *, out: Callable[[str], None] = print, ask: Callable[[str], str] = input,
        environ: Mapping[str, str] | None = None, registry: ProviderRegistry | None = None,
        transport: Transport | None = None, committed: Callable[[Path], bool] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rubric_run_models.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--recheck", action="store_true", help="re-check the stored attempts under Amendment A2; sends nothing")
    parser.add_argument("--model")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)
    root: Path = args.root
    if args.live != bool(args.model):
        raise Stop(EXIT_INVALID, "--live and --model go together")
    protocol, guideline, items = _load(root)
    if args.recheck:
        for m in protocol.models:
            folder = root / RAW / run_id(m) / "attempts"
            valid = made = 0
            for item in items.items:
                records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob(f"{item.item_id}-attempt*.json"))]
                if not records:
                    continue
                answer, _category, _used, newly = amended_final(records)
                valid += answer is not None
                made += newly and max(records, key=lambda r: r["attempt"]).get("answer") is None
            out(f"{m.name}: {valid} of {len(items.items)} Items valid after the re-check; {made} made valid by Amendment A2")
        return EXIT_OK
    ledger = Ledger(root / LEDGER_PATH)
    pending = _pending_maximum(root, protocol, guideline, items)
    _show(protocol, pending, out)
    lines, problems = _gate_lines(ledger, sum(f["maximum_usd"] for f in pending.values()))
    for line in lines:
        out(line)
    if not args.live:
        out("gates: PASS" if not problems else "gates: FAIL: " + "; ".join(problems))
        return EXIT_OK if not problems else EXIT_REFUSED
    if problems:
        raise Stop(EXIT_REFUSED, "; ".join(problems))
    entry = next((m for m in protocol.models if m.name == args.model), None)
    if entry is None:
        raise Stop(EXIT_INVALID, f"no model named {args.model!r} in the Model_Protocol")
    if entry.name not in pending:
        raise Stop(EXIT_REFUSED, f"the summary of {run_id(entry)} exists; a run is never repeated")
    is_committed = committed or git_committed(root)
    if not is_committed(root / PROTOCOL):
        raise Stop(EXIT_REFUSED, f"{PROTOCOL.as_posix()} is not committed or differs from its commit")
    api_key = _key(root, entry.provider, os.environ if environ is None else environ)
    if ask(f"Type {entry.name} to send up to {2 * len(items.items)} requests to {entry.provider}: ").strip() != entry.name:
        raise Stop(EXIT_REFUSED, "not confirmed; nothing was sent")
    provider = (registry or default_registry()).get(entry.provider)
    ctx = RunContext(entry=entry, protocol=protocol, guideline=guideline, provider=provider, transport=transport or _real_transport(),
                     api_key=api_key, ledger=ledger, run_folder=root / RAW / run_id(entry))
    try:
        summary = run_model(ctx, items.items)
    except RunRefused as error:
        raise Stop(EXIT_BUDGET, f"stopped: {error}") from None
    path = root / SUMMARIES / f"{run_id(entry)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    out(f"{run_id(entry)}: {summary['valid_items']} of {summary['expected_items']} Items valid, {summary['attempts']} attempts, "
        f"cost {summary['cost_usd']:.6f} USD; summary {path.relative_to(root).as_posix()}")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except Stop as stop:
        print(stop, file=sys.stderr)
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
