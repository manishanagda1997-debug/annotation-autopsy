"""scripts/approve_results_wording.py on a temporary copy of the catalogue; the real catalogue is never changed."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "approve_results_wording.py"
CATALOGUE = '''ENTRIES = (
    _a("results.done", "Already approved", "Test"),
    _p("results.one", "First proposed", "Test"),
    _p("results.two", "Second proposed", "Test"),
    _p("results.three", "Third proposed", "Test"),
)
'''


@pytest.fixture
def script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    spec = importlib.util.spec_from_file_location("approve_results_wording", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    copy = tmp_path / "messages.py"
    copy.write_text(CATALOGUE, encoding="utf-8")
    monkeypatch.setattr(module, "MESSAGES", copy)
    return module, copy


def test_all_proposed_except_leaves_the_named_keys_proposed(script) -> None:  # noqa: ANN001
    module, copy = script
    assert module.main(["--all-proposed", "--except", "results.two"]) == 0
    text = copy.read_text(encoding="utf-8")
    assert '_a("results.one"' in text and '_a("results.three"' in text and '_p("results.two"' in text
    assert '_a("results.done"' in text


def test_mistyped_except_key_is_refused_and_nothing_changes(script) -> None:  # noqa: ANN001
    module, copy = script
    assert module.main(["--all-proposed", "--except", "results.tow"]) == 2
    assert copy.read_text(encoding="utf-8") == CATALOGUE


def test_except_without_all_proposed_is_refused(script) -> None:  # noqa: ANN001
    module, copy = script
    assert module.main(["results.one", "--except", "results.two"]) == 2
    assert copy.read_text(encoding="utf-8") == CATALOGUE


def test_named_keys_still_work(script) -> None:  # noqa: ANN001
    module, copy = script
    assert module.main(["results.one"]) == 0
    text = copy.read_text(encoding="utf-8")
    assert '_a("results.one"' in text and '_p("results.two"' in text
