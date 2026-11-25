"""Task 7.7: run script, configuration and local-only binding."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import run_app
from annotation_autopsy.app.web.config import DEFAULT_DECISIONS, REPO_ROOT, demo_config
from tests.support.decision_tools import snapshot

APP_SRC = REPO_ROOT / "src" / "annotation_autopsy" / "app"
ABSOLUTE = re.compile(r"""["'](?:[A-Za-z]:[\\/]|/(?:home|Users|tmp|var|etc)/)""")


def test_script_binds_to_127_0_0_1_only(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}
    monkeypatch.setattr("flask.Flask.run", lambda self, **kw: seen.update(kw))
    assert run_app.main(["--demo", "--host", "localhost", "--port", "5050"]) == 0
    assert seen["host"] == "127.0.0.1" and seen["port"] == 5050 and seen["debug"] is False


def test_script_rejects_a_host_argument_other_than_loopback(capsys: pytest.CaptureFixture[str]) -> None:
    for host in ("0.0.0.0", "192.168.1.10", "example.org"):
        with pytest.raises(SystemExit) as caught:
            run_app.parse_args(["--host", host])
        assert caught.value.code == 2
    assert "binds to this machine only" in capsys.readouterr().err


def test_default_decisions_folder_is_data_processed_decisions() -> None:
    assert DEFAULT_DECISIONS == Path("data") / "processed" / "decisions"
    assert demo_config(REPO_ROOT).decisions_dir == REPO_ROOT / "data" / "processed" / "decisions"
    assert run_app.build_config(False).decisions_dir == REPO_ROOT / "data" / "processed" / "decisions"


def test_demo_mode_uses_a_temporary_decisions_folder_and_leaves_the_bundle_unchanged(tmp_path: Path) -> None:
    bundle = REPO_ROOT / "data" / "demo_samples" / "decisions"
    before = snapshot(bundle)
    config = run_app.build_config(True, temp_dir=tmp_path)
    assert config.decisions_dir == tmp_path / "decisions" and snapshot(config.decisions_dir) == before
    assert snapshot(bundle) == before


def test_no_absolute_paths_in_app_code() -> None:
    for path in APP_SRC.rglob("*.py"):
        assert not ABSOLUTE.search(path.read_text(encoding="utf-8")), path.name


def test_no_network_client_import_in_the_run_script() -> None:
    tree = ast.parse(Path(run_app.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not {n for n in names if n.split(".")[0] in {"socket", "requests", "urllib", "http", "httpx"}}
