"""Stage 4 tests never see a real key: the provider key variables are removed from the environment of every test.

The names come from the committed ``providers.json``. No value is read, printed or stored.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

PROVIDERS_FILE = Path(__file__).resolve().parents[2] / "data" / "model_answers" / "providers.json"


def key_variable_names() -> list[str]:
    document = json.loads(PROVIDERS_FILE.read_text(encoding="utf-8"))
    return [entry["key_env"] for entry in document["providers"]]


@pytest.fixture(autouse=True)
def _no_real_keys(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in key_variable_names():
        monkeypatch.delenv(name, raising=False)
    yield
