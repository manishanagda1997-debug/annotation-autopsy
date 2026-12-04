"""Configuration of the Stage 11 results pages (app-results design section 2)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ENV_FOLDERS = {"engine_dev_record_folder": "AA_ENGINE_DEV_RECORD_FOLDER",
               "engine_dev_output_folder": "AA_ENGINE_DEV_OUTPUT_FOLDER",
               "heldout_record_folder": "AA_HELDOUT_RECORD_FOLDER",
               "protected_store": "AA_PROTECTED_STORE"}
ENV_ENGINE_V1_COMMIT = "AA_ENGINE_V1_COMMIT"


class ResultsConfigError(ValueError):
    """A results folder setting is refused. The message names the setting only."""


@dataclass(frozen=True)
class ResultsConfig:
    repo_root: Path
    engine_dev_record_folder: Path | None = None
    engine_dev_output_folder: Path | None = None
    heldout_record_folder: Path | None = None
    protected_store: Path | None = None
    retention_days: int = 30
    access_log_retention_days: int = 365
    engine_v1_commit: str | None = None  # the commit of the engine-v1 tag, supplied by the owner (the App runs no Git)
    engine_dev_published_summary: bool = False  # turns on the Published_Summary_Page; run_app.py sets it only with --demo

    def __post_init__(self) -> None:
        if self.protected_store is not None:
            try:
                self.protected_store.resolve().relative_to(self.repo_root.resolve())
            except ValueError:
                return
            raise ResultsConfigError("protected_store must be outside the repository")


def results_config_from_env(repo_root: Path) -> ResultsConfig:
    """Folders from environment variables of this process; an unset variable leaves its page pending."""
    values = {name: Path(os.environ[var]) for name, var in ENV_FOLDERS.items() if os.environ.get(var)}
    commit = os.environ.get(ENV_ENGINE_V1_COMMIT) or None
    return ResultsConfig(repo_root=repo_root, engine_v1_commit=commit, **values)
