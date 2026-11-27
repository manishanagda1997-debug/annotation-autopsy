"""Run the Stage 4 model answers for one provider and one dataset (task 8.4; Requirements 7, 9, 10 and 11).

Dry run is the default: it renders every prompt, estimates tokens and prints the projected maximum cost. It
sends nothing and needs no key. ``--live`` sends requests, and only the owner starts it, in a separate
terminal the owner opened, never from Kiro (R3.6, R10.8).

The script refuses a combination, in both modes, unless gate M2 holds for it: the files ``provider_terms.json``
and ``dataset_use.json`` match ``approvals/M2.json``, the provider terms are approved (the paid tier where
one is required), the dataset licence is confirmed and ``dataset_use.json`` holds an ``approved`` record for that exact
dataset and provider. ``--live`` also needs every other gate file (M3, M3R, M4, M5, M6, M7) to be present with
current hashes, including the M5 fingerprint of the manifest that is run.

The script works only through the ``Provider`` protocol and a registry of providers. It names no provider.
It reads a key only from the environment variable that ``providers.json`` names for the provider, and never
prints it. It never opens an environment file.

A provider that reports ``local = True`` (Requirement 13) has no entry in ``providers.json`` and needs no key: the
script does not look at the environment for it. Its dataset approval is the local-only record of
``dataset_use.json`` (Requirement 3, criterion 9). Gate M3 must list ``local_model_approved.json`` for it. ``--live``
also needs ``local_model.json`` to hold a session recorded today, with the cloud-disabled log line and the listening
address, a model tag and digest equal to the approved file, ``--model-id`` equal to the approved tag, and a plan
``num_ctx`` that is not above the approved context length and equals the ``num_ctx`` of the session record.

Command line
------------
``--provider NAME``     required, a provider of the registry
``--dataset-id ID``     required
``--model-id ID``       required, the exact model ID; it needs a price record in ``prices.json``
``--live``              send requests (default: dry run; ``--dry-run`` says it explicitly)
``--new-attempt``       send a new attempt for the Cases named by ``--case-key`` that already have an attempt
``--case-key KEY``      limit the run to this Case (repeatable); ``--new-attempt`` needs at least one
``--root DIR``          repository root (default: the real one)

Exit codes: 0 ok; 2 invalid arguments, document or table; 3 refused by a gate, a combination, the licence or a
missing key variable; 4 an approved artefact changed after its approval; 5 stopped by a budget refusal (or a dry
run above the Planned_Budget); 6 stopped by a retry limit, a provider error that stops the provider, or a corrupt
ledger or records file.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
_SRC = str(REPO_ROOT / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from annotation_autopsy.ingest.study.docs import DocumentError, read_document  # noqa: E402
from annotation_autopsy.model_answers.allowlist import AllowlistError, load_allowlists  # noqa: E402
from annotation_autopsy.model_answers.budget import PLANNED_BUDGET_USD, BudgetError, Ledger, LedgerError  # noqa: E402
from annotation_autopsy.model_answers.case_inputs import CaseInputError, CaseInputs, build_case_inputs, write_case_inputs  # noqa: E402
from annotation_autopsy.model_answers.config import Allowlist, ProvidersFile  # noqa: E402
from annotation_autopsy.model_answers.gates import (  # noqa: E402
    LEDGER_PATH,
    PROVIDERS_PATH,
    GateProblems,
    check_gate,
    check_live_gates,
    required_artefacts,
)
from annotation_autopsy.model_answers.local_model import LocalModelRefused, require_local_model  # noqa: E402
from annotation_autopsy.model_answers.provider_terms import (  # noqa: E402
    CombinationRefused,
    require_combination_approved,
    require_local_combination_approved,
)
from annotation_autopsy.model_answers.providers.base import Provider, Transport, scrub  # noqa: E402
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry, UnknownProvider, default_registry  # noqa: E402
from annotation_autopsy.model_answers.records import RecordError, run_folder  # noqa: E402
from annotation_autopsy.model_answers.runner import (  # noqa: E402
    Engine,
    RunFiles,
    RunSetup,
    RunTally,
    SetupError,
    dry_run_report,
    finalize_run,
    load_setup,
    utc_now,
)

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_REFUSED = 3
EXIT_CHANGED = 4
EXIT_BUDGET = 5
EXIT_STOPPED = 6
STOP_CODES: dict[str, int] = {"budget": EXIT_BUDGET, "retry_limit": EXIT_STOPPED, "provider_stopped": EXIT_STOPPED, "ledger": EXIT_STOPPED}

LicenceCheck = Callable[[str, Path], object]


class Stop(Exception):
    """The script stops with an exit code. The message holds no key and no dataset text."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class Dependencies:
    """What a test replaces: the registry, the transport, the environment, the licence check and the clocks."""

    registry: ProviderRegistry
    transport: Transport | None
    variables: Mapping[str, str]
    licence_check: LicenceCheck | None
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    now: Callable[[], str]


def _real_transport() -> Transport:
    """The one place that loads the network module. Only a live run that passed every gate gets here."""
    from model_transport import send

    return send


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_model_answers.py", description=__doc__.split("\n")[0], allow_abbrev=False)
    parser.add_argument("--provider", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--new-attempt", action="store_true")
    parser.add_argument("--case-key", action="append", default=[])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    return parser


def _check_arguments(args: argparse.Namespace) -> None:
    if args.live and args.dry_run:
        raise Stop(EXIT_INVALID, "--live and --dry-run exclude each other")
    if args.new_attempt and not args.case_key:
        raise Stop(EXIT_INVALID, "--new-attempt needs at least one --case-key, so no Case is repeated by accident")
    if args.new_attempt and not args.live:
        raise Stop(EXIT_INVALID, "--new-attempt is a live option")


# ---------------------------------------------------------------- checks before anything is read or sent


def _is_local(provider: Provider) -> bool:
    """True for a provider that runs on this computer only. It has no key and no entry in ``providers.json``."""
    return getattr(provider, "local", False) is True


def _provider_and_key_name(root: Path, registry: ProviderRegistry, name: str) -> tuple[Provider, str | None]:
    try:
        provider = registry.get(name)
    except UnknownProvider:
        raise Stop(EXIT_INVALID, f"provider {name!r} is not in the registry") from None
    if _is_local(provider):
        return provider, None
    try:
        entries = read_document(root / PROVIDERS_PATH, ProvidersFile).providers
    except DocumentError as error:
        raise Stop(EXIT_INVALID, str(error)) from None
    names = {entry.provider: entry.key_env for entry in entries}
    if name not in names:
        raise Stop(EXIT_INVALID, f"providers.json has no entry for {name!r}")
    return provider, names[name]


def _allowlist(root: Path, dataset_id: str) -> Allowlist:
    try:
        found = [a for a in load_allowlists(root).values() if a.dataset_id == dataset_id]
    except AllowlistError as error:
        raise Stop(EXIT_INVALID, f"an Allowlist is invalid: {error}") from None
    if len(found) != 1:
        raise Stop(EXIT_INVALID, f"dataset {dataset_id!r} has no single Allowlist")
    return found[0]


def _raise_for(problems: GateProblems) -> None:
    if problems.changed:
        raise Stop(EXIT_CHANGED, "; ".join(problems.changed + problems.missing))
    if problems.missing:
        raise Stop(EXIT_REFUSED, "; ".join(problems.missing))


def _check_gates(args: argparse.Namespace, task_type: str, licence_check: LicenceCheck | None, *, local: bool = False) -> None:
    """Gate M2 and the combination in both modes. Every other gate as well for ``--live``. Reads no dataset text."""
    root: Path = args.root
    if args.live:
        _raise_for(check_live_gates(root, args.dataset_id, task_type, args.provider if local else None))
    else:
        _raise_for(check_gate(root, "M2", required_artefacts("M2", args.dataset_id, task_type)))
    try:
        if local:
            require_local_combination_approved(args.dataset_id, root, licence_check=licence_check)
        else:
            require_combination_approved(args.dataset_id, args.provider, root, licence_check=licence_check)
    except CombinationRefused as refusal:
        raise Stop(EXIT_REFUSED, "; ".join(refusal.reasons)) from None


def _check_local_model(args: argparse.Namespace, today: str, num_ctx: int | None = None) -> None:
    """A live local run needs today's record of the server session and the approved model (R13.4, R13.5)."""
    try:
        require_local_model(args.root, args.model_id, today, num_ctx)
    except LocalModelRefused as refusal:
        raise Stop(EXIT_REFUSED, "; ".join(refusal.reasons)) from None


def _read_key(environ: Mapping[str, str], variable: str) -> str:
    """The key value from the environment variable. A missing one is reported by name only."""
    value = environ.get(variable, "")
    if not value.strip():
        raise Stop(EXIT_REFUSED, f"environment variable {variable} is not set")
    return value


# ---------------------------------------------------------------- loading


def _load(args: argparse.Namespace, allowlist: Allowlist) -> RunSetup:
    try:
        setup = load_setup(args.root, args.provider, args.dataset_id, args.model_id, allowlist)
    except SetupError as error:
        raise Stop(EXIT_INVALID, str(error)) from None
    unknown = [k for k in args.case_key if k not in setup.case_keys]
    if unknown:
        raise Stop(EXIT_INVALID, f"{len(unknown)} --case-key value(s) are not in the manifest")
    return setup


def _case_inputs(setup: RunSetup) -> CaseInputs:
    try:
        return build_case_inputs(setup.allowlist, setup.root, case_keys=setup.case_keys)
    except CaseInputError as error:
        raise Stop(EXIT_INVALID, str(error)) from None


# ---------------------------------------------------------------- modes


def _dry_run(setup: RunSetup, case_inputs: CaseInputs, ledger: Ledger) -> int:
    report = dry_run_report(setup, case_inputs)
    totals = report["totals"]
    spent = ledger.usage()
    projected = spent.planned_usd + totals["max_cost_usd"]
    print("DRY RUN: no request is sent and no key is read")
    print(f"run_id: {setup.run_id}")
    print(f"cases in manifest: {len(setup.case_keys)}; with a Case_Input: {len(case_inputs.cases)}; without: {len(setup.case_keys) - len(case_inputs.cases)}")
    print(f"planned requests: {totals['planned_requests']}; estimated input tokens: {totals['estimated_input_tokens']}")
    print(f"projected maximum cost of first attempts, US dollars: {totals['max_cost_usd']:.6f}")
    print(f"planned bucket already spent or reserved, US dollars: {spent.planned_usd:.6f}")
    print(f"within the Planned_Budget of {PLANNED_BUDGET_USD:.2f}: {projected <= PLANNED_BUDGET_USD}")
    return EXIT_OK if projected <= PLANNED_BUDGET_USD else EXIT_BUDGET


def _print_result(tally: RunTally, secrets: Sequence[str], files: RunFiles, root: Path) -> None:
    lines = [
        f"first attempts: {tally.first_attempts}; new attempts: {tally.repeat_attempts}; retries: {tally.retries}",
        f"reused without a request: {tally.reused}; skipped (already attempted): {tally.skipped_existing}; without a Case_Input: {tally.without_input}",
        f"excluded as too long for num_ctx (not sent, not cut): {tally.excluded}",
        "statuses: " + ", ".join(f"{k}={v}" for k, v in sorted(tally.statuses.items())),
        f"stopped: {tally.stop_reason} ({tally.stop_message})" if tally.stop_reason else "stopped: no",
        f"summary: {files.summary.relative_to(root).as_posix()}",
    ]
    print(scrub("\n".join(lines), secrets))


def _live(args: argparse.Namespace, setup: RunSetup, provider: Provider, case_inputs: CaseInputs, ledger: Ledger, deps: Dependencies, key: str) -> int:
    write_case_inputs(case_inputs, run_folder(setup.root, setup.run_id))
    transport = deps.transport if deps.transport is not None else _real_transport()
    engine = Engine(
        setup, provider, transport, key, ledger, case_inputs,
        new_attempt_cases=args.case_key if args.new_attempt else (),
        only_cases=args.case_key or None,
        clock=deps.clock, sleep=deps.sleep, now=deps.now,
    )
    tally = engine.run()
    files = finalize_run(setup, engine)
    print(f"LIVE run {setup.run_id}")
    _print_result(tally, [key], files, setup.root)
    return STOP_CODES.get(tally.stop_reason or "", EXIT_OK)


def _run(args: argparse.Namespace, deps: Dependencies, secrets: list[str]) -> int:
    _check_arguments(args)
    provider, key_variable = _provider_and_key_name(args.root, deps.registry, args.provider)
    allowlist = _allowlist(args.root, args.dataset_id)
    _check_gates(args, allowlist.task_type, deps.licence_check, local=key_variable is None)
    if key_variable is None and args.live:
        _check_local_model(args, deps.now()[:10])
    key = _read_key(deps.variables, key_variable) if args.live and key_variable is not None else ""
    secrets.append(key)
    setup = _load(args, allowlist)
    if key_variable is None and args.live:
        _check_local_model(args, deps.now()[:10], setup.settings.num_ctx)
    ledger = Ledger(args.root / LEDGER_PATH)
    case_inputs = _case_inputs(setup)
    if not args.live:
        return _dry_run(setup, case_inputs, ledger)
    return _live(args, setup, provider, case_inputs, ledger, deps, key)


def main(
    argv: Sequence[str] | None = None,
    *,
    registry: ProviderRegistry | None = None,
    transport: Transport | None = None,
    environ: Mapping[str, str] | None = None,
    licence_check: LicenceCheck | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], str] = utc_now,
) -> int:
    """Run the script and return the exit code. Every dependency can be replaced by a test."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_INVALID
    deps = Dependencies(registry or default_registry(), transport, os.environ if environ is None else environ, licence_check, clock, sleep, now)
    secrets: list[str] = []
    try:
        return _run(args, deps, secrets)
    except Stop as stop:
        code, message = stop.code, stop.message
    except (RecordError, LedgerError, BudgetError) as error:
        code, message = EXIT_STOPPED, str(error)
    except Exception as exc:  # unexpected: the type name only, never the text of a provider or an exception
        code, message = EXIT_INVALID, f"unexpected failure ({type(exc).__name__})"
    print(f"ERROR {scrub(message, secrets)}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
