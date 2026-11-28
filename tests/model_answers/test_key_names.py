"""Key variable names live only in providers.json, and providers.json holds names only (R3.6, P23)."""

from __future__ import annotations

import json
from pathlib import Path

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.config import ProvidersFile
from tests.support.study_scans import scan_env_and_keys

PROVIDERS_PATH = REPO_ROOT / "data" / "model_answers" / "providers.json"


def _providers() -> ProvidersFile:
    return ProvidersFile.model_validate(json.loads(PROVIDERS_PATH.read_text(encoding="utf-8")))


def test_providers_file_holds_names_only() -> None:
    providers = _providers()
    assert sorted(p.provider for p in providers.providers) == ["anthropic", "google", "groq", "openai"]
    data = json.loads(PROVIDERS_PATH.read_text(encoding="utf-8"))
    assert set(data) == {"providers"}
    assert all(set(entry) == {"provider", "key_env"} for entry in data["providers"])


def test_no_source_file_names_a_key_variable_or_env_file() -> None:
    names = [p.key_env for p in _providers().providers]
    for folder in ("src", "scripts"):
        for path in (REPO_ROOT / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert not [n for n in names if n in text], path
            assert ".env" not in text.replace("os.environ", ""), path


def test_scan_still_reports_a_planted_secret(tmp_path: Path) -> None:
    for folder in ("src", "scripts"):
        target = tmp_path / folder / "annotation_autopsy" / "model_answers"
        target.mkdir(parents=True)
        (target / "planted.py").write_text('KEY = "sk-' + "a1B2c3D4" * 4 + '"\n', encoding="utf-8")
        found = scan_env_and_keys(tmp_path)
        assert any("planted.py" in v.module and "key-like" in v.reason for v in found), found
        (target / "planted.py").unlink()
    (tmp_path / "scripts" / "named.py").write_text('NAME = "SOME_API_KEY"\n', encoding="utf-8")
    assert any("named.py" in v.module for v in scan_env_and_keys(tmp_path))
