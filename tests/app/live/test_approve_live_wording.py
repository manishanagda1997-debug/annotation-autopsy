"""scripts/approve_live_wording.py on temporary copies; the real catalogue and text file are never changed."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from annotation_autopsy.app import messages as real

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "approve_live_wording.py"
CATALOGUE = '''LIVE_ENTRIES = (
    _a("live.done", "Already approved", "Test"),
    _p("live.one", "First \\"proposed\\"", "Test"),
    _p("live.two", "Second proposed", "Test"),
    _p("live.three", "Third {x}", "Test"),
)
'''
STRINGS = '''{
  "file_version": "1",
  "entries": {
    "a.done": {"text": "Done", "status": "approved"},
    "a.one": {"text": "One \\"q\\"", "status": "pending"},
    "a.two": {"text": "Two", "status": "pending"},
    "a.three": {"text": "Three", "status": "pending"}
  }
}
'''


@pytest.fixture
def script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    spec = importlib.util.spec_from_file_location("approve_live_wording", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    messages, strings = tmp_path / "messages.py", tmp_path / "strings.json"
    messages.write_text(CATALOGUE, encoding="utf-8", newline="")
    strings.write_text(STRINGS, encoding="utf-8", newline="")
    monkeypatch.setattr(module, "MESSAGES", messages)
    monkeypatch.setattr(module, "STRINGS", strings)
    return module, messages, strings


def test_named_app_key_switches_and_prints_it(script, capsys) -> None:  # noqa: ANN001
    module, messages, strings = script
    assert module.main(["live.one"]) == 0
    assert "live.one" in capsys.readouterr().out
    assert messages.read_text(encoding="utf-8") == CATALOGUE.replace('_p("live.one"', '_a("live.one"')
    assert strings.read_text(encoding="utf-8") == STRINGS


def test_all_proposed_except_leaves_the_named_key_proposed(script) -> None:  # noqa: ANN001
    module, messages, _ = script
    assert module.main(["--all-proposed", "--except", "live.two"]) == 0
    text = messages.read_text(encoding="utf-8")
    assert '_a("live.one"' in text and '_a("live.three"' in text and '_p("live.two"' in text


def test_unknown_approved_and_mistyped_except_keys_are_refused(script) -> None:  # noqa: ANN001
    module, messages, strings = script
    assert module.main(["live.nope"]) == 2
    assert module.main(["live.done"]) == 2
    assert module.main(["--all-proposed", "--except", "live.tow"]) == 2
    assert module.main(["live.one", "--except", "live.two"]) == 2
    assert module.main([]) == 2
    assert messages.read_text(encoding="utf-8") == CATALOGUE
    assert strings.read_text(encoding="utf-8") == STRINGS


def test_extension_named_and_all_except(script) -> None:  # noqa: ANN001
    module, messages, strings = script
    assert module.main(["--extension", "a.one"]) == 0
    assert module.main(["--extension", "--all-proposed", "--except", "a.three"]) == 0
    entries = json.loads(strings.read_text(encoding="utf-8"))["entries"]
    assert [e["status"] for e in entries.values()] == ["approved", "approved", "approved", "pending"]
    assert entries["a.one"]["text"] == 'One "q"'
    assert messages.read_text(encoding="utf-8") == CATALOGUE


def test_extension_refuses_app_key_approved_key_and_mistyped_except(script) -> None:  # noqa: ANN001
    module, _, strings = script
    assert module.main(["--extension", "live.one"]) == 2
    assert module.main(["--extension", "a.done"]) == 2
    assert module.main(["--extension", "--all-proposed", "--except", "a.tow"]) == 2
    assert strings.read_text(encoding="utf-8") == STRINGS


def test_crlf_line_endings_are_kept(script) -> None:  # noqa: ANN001
    module, messages, _ = script
    messages.write_bytes(CATALOGUE.replace("\n", "\r\n").encode("utf-8"))
    assert module.main(["live.one"]) == 0
    data = messages.read_bytes()
    assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")


def test_approved_live_entry_renders_while_blocked_one_does_not(script) -> None:  # noqa: ANN001
    """The helper the script switches to yields an entry that LIVE-style catalogues render."""
    module, messages, _ = script
    assert module.main(["live.one"]) == 0
    namespace = {"_a": real._a, "_p": real._p}
    exec(messages.read_text(encoding="utf-8"), namespace)  # the temporary copy, made-up entries only
    catalogue = real.Catalogue(namespace["LIVE_ENTRIES"])
    assert catalogue.render("live.one") == 'First "proposed"'
    with pytest.raises(real.BlockedMessageError):
        catalogue.render("live.two")
    assert catalogue.entry("live.one").source == real.LIVE_APPROVED_SOURCE
