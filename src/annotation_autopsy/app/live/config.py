"""Configuration of the Stage 13 live activity recorder (live-activity-recorder design, module table).

The values come from environment variables of the owner's own process. The salt is never held here: only the name of
its source is, so a repr or a log of the configuration cannot reveal it. The receiver binds to 127.0.0.1 only.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ENV_STORE = "AA_LIVE_STORE"
ENV_SALT = "WATCH_REPORT_SALT"
ENV_EXTENSION_ORIGIN = "AA_LIVE_EXTENSION_ORIGIN"
ENV_OWN_SESSION_EVIDENCE = "AA_LIVE_OWN_SESSION_EVIDENCE"

BIND_HOST = "127.0.0.1"
# Owner-confirmed limits (requirements, introduction and Requirement 8).
CODE_VALID_MINUTES = 5
SESSION_LIFETIME_HOURS = 2
MAX_BODY_BYTES = 8 * 1024
MAX_EVENTS_PER_MINUTE = 120
STATE_SAVE_SECONDS = 30

_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")


class LiveConfigError(ValueError):
    """A live setting is refused. The message names the setting only and never a value."""


@dataclass(frozen=True)
class LiveConfig:
    extension_origin: str
    store_path: Path
    repo_root: Path
    salt_env_name: str = ENV_SALT
    host: str = BIND_HOST
    code_valid_minutes: int = CODE_VALID_MINUTES
    session_lifetime_hours: int = SESSION_LIFETIME_HOURS
    max_body_bytes: int = MAX_BODY_BYTES
    max_events_per_minute: int = MAX_EVENTS_PER_MINUTE
    state_save_seconds: int = STATE_SAVE_SECONDS
    own_session_evidence: Path | None = None  # the path only; the file is read and checked by app/live/evidence.py

    def __post_init__(self) -> None:
        if not _ORIGIN.match(self.extension_origin):
            raise LiveConfigError("extension_origin must be a chrome-extension origin with a 32-letter identifier")
        if self.host != BIND_HOST:
            raise LiveConfigError("host must be 127.0.0.1")
        try:
            self.store_path.resolve().relative_to(self.repo_root.resolve())
        except ValueError:
            return
        raise LiveConfigError("store_path must be outside the repository")


def live_config_from_env(repo_root: Path, environ: Mapping[str, str] | None = None) -> LiveConfig | None:
    """The live configuration, or ``None`` when the store folder or the extension origin is not set.

    ``None`` leaves the live pages in their pending state. A set but refused value raises ``LiveConfigError``.
    """
    env = os.environ if environ is None else environ
    store, origin = env.get(ENV_STORE), env.get(ENV_EXTENSION_ORIGIN)
    if not store or not origin:
        return None
    evidence = env.get(ENV_OWN_SESSION_EVIDENCE)
    return LiveConfig(extension_origin=origin, store_path=Path(store), repo_root=repo_root,
                      own_session_evidence=Path(evidence) if evidence else None)
