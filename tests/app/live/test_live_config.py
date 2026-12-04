"""LiveConfig: environment reading, 127.0.0.1 binding, store outside the repository, demo config leaves it null."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.app.live.config import (
    ENV_EXTENSION_ORIGIN,
    ENV_STORE,
    LiveConfig,
    LiveConfigError,
    live_config_from_env,
)
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config

ORIGIN = "chrome-extension://" + "a" * 32


def test_demo_config_leaves_live_null() -> None:
    assert demo_config().live is None


def test_unset_environment_gives_none(tmp_path: Path) -> None:
    assert live_config_from_env(REPO_ROOT, {}) is None
    assert live_config_from_env(REPO_ROOT, {ENV_STORE: str(tmp_path)}) is None


def test_environment_gives_confirmed_limits(tmp_path: Path) -> None:
    config = live_config_from_env(REPO_ROOT, {ENV_STORE: str(tmp_path), ENV_EXTENSION_ORIGIN: ORIGIN})
    assert config is not None
    assert config.host == "127.0.0.1"
    assert (config.code_valid_minutes, config.session_lifetime_hours) == (5, 2)
    assert (config.max_body_bytes, config.max_events_per_minute, config.state_save_seconds) == (8192, 120, 30)
    assert config.store_path == tmp_path


def test_refuses_store_inside_repository() -> None:
    with pytest.raises(LiveConfigError, match="store_path"):
        LiveConfig(extension_origin=ORIGIN, store_path=REPO_ROOT / "data" / "live", repo_root=REPO_ROOT)


@pytest.mark.parametrize("origin", ["https://example.org", "chrome-extension://short", "http://127.0.0.1:5000", ""])
def test_refuses_other_origins(origin: str, tmp_path: Path) -> None:
    with pytest.raises(LiveConfigError) as caught:
        LiveConfig(extension_origin=origin, store_path=tmp_path, repo_root=REPO_ROOT)
    assert origin not in str(caught.value) or origin == ""


def test_refuses_other_host(tmp_path: Path) -> None:
    with pytest.raises(LiveConfigError, match="host"):
        LiveConfig(extension_origin=ORIGIN, store_path=tmp_path, repo_root=REPO_ROOT, host="0.0.0.0")
