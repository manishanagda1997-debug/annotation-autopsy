"""Shared command-line pieces of the benchmark scripts (design Mechanism 4; Req 3).

``add_output_args`` adds the required ``--output-folder`` (no default, no environment variable, no config
file), ``--create-output-folder`` and ``--overwrite``. ``run`` wraps a script's ``main``: a ``BenchmarkError``
is reported through the catalogue with its exit code, an argparse usage error exits 2, and any other exception
prints only its class name and exits 70. Exit codes: 0 ok, 1 a check failed, 2 usage or input error,
3 refused, 70 internal error.
"""
from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

from annotation_autopsy.benchmark.tools.output import (
    EXIT_INTERNAL,
    EXIT_USAGE,
    BenchmarkError,
    BenchmarkErrors,
    Reporter,
    install_excepthook,
)

Main = Callable[[Sequence[str] | None], int]


def add_output_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output-folder", type=Path, required=True)
    parser.add_argument("--create-output-folder", action="store_true")
    parser.add_argument("--overwrite", action="store_true")


def run(main: Main, argv: Sequence[str] | None = None, reporter: Reporter | None = None) -> int:
    """Call ``main(argv)`` and turn every outcome into an exit code, printing only catalogue messages."""
    report = reporter if reporter is not None else Reporter()
    install_excepthook()
    try:
        return main(argv)
    except BenchmarkError as error:
        return report.error(error)
    except BenchmarkErrors as errors:
        return report.errors(errors)
    except SystemExit as exc:  # argparse has already named the missing or bad argument
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    except Exception as exc:  # noqa: BLE001 - every other failure shows its class name only
        report.internal(exc)
        return EXIT_INTERNAL
