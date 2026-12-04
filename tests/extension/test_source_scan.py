"""Static source scans of the live recorder extension (Requirements 3.1 to 3.3, 13.1, 15.12).

The scans read comments away first, so a comment that says what the code never does is not
counted as use. A static scan shows only what the source names; it does not replace the manual
checklist.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension" / "live-recorder"
CODE_FILES = sorted(p for p in EXT.rglob("*") if p.suffix in {".js", ".mjs", ".html"})
SHIPPED_CODE = [p for p in CODE_FILES if p.parent.name != "tools"]
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
LINE_COMMENT = re.compile(r"(?m)(^|\s)//.*$")


def _code(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    text = BLOCK_COMMENT.sub("", text)
    text = HTML_COMMENT.sub("", text)
    return LINE_COMMENT.sub(r"\1", text)


def _rel(path: Path) -> str:
    return path.relative_to(EXT).as_posix()


def test_scan_finds_the_expected_sources() -> None:
    names = {_rel(p) for p in CODE_FILES}
    assert "background/service_worker.js" in names
    assert "content/practice_page.js" in names
    assert "logic/recorder_logic.js" in names


@pytest.mark.parametrize("path", CODE_FILES, ids=_rel)
def test_no_clipboard_reading_call(path: Path) -> None:
    code = _code(path)
    for banned in (
        r"navigator\s*\.\s*clipboard",
        r"clipboardData",
        r"execCommand",
        r"clipboardRead",
        r"clipboardWrite",
        r"\bclipboard\b",
    ):
        assert not re.search(banned, code, re.IGNORECASE), f"{banned} in {_rel(path)}"


@pytest.mark.parametrize("path", CODE_FILES, ids=_rel)
def test_no_key_content_or_screenshot_call(path: Path) -> None:
    code = _code(path)
    for banned in (
        r"\.key\b",
        r"\.keyCode\b",
        r"\.which\b",
        r"\b(?:event|evt|ev|e)\.code\b",
        r"addEventListener\(\s*[\"'](keydown|keyup|keypress|beforeinput)[\"']",
        r"\bonkey(down|up|press)\b",
        r"captureVisibleTab",
        r"getDisplayMedia",
        r"getUserMedia",
        r"desktopCapture",
        r"tabCapture",
        r"html2canvas",
        r"toDataURL",
    ):
        assert not re.search(banned, code), f"{banned} in {_rel(path)}"


@pytest.mark.parametrize("path", CODE_FILES, ids=_rel)
def test_no_remote_code_eval_or_inline_script(path: Path) -> None:
    code = _code(path)
    for banned in (
        r"\beval\s*\(",
        r"new\s+Function\b",
        r"importScripts",
        r"setTimeout\(\s*[\"'`]",
        r"setInterval\(\s*[\"'`]",
        r"javascript:",
        r"\son[a-z]+\s*=\s*[\"']",
        r"<script(?![^>]*\bsrc=)",
        r"<script[^>]*\bsrc=[\"']https?:",
        r"<link[^>]*href=[\"']https?:",
        r"<iframe",
        r"\.innerHTML\s*=",
        r"insertAdjacentHTML",
        r"document\.write",
    ):
        assert not re.search(banned, code), f"{banned} in {_rel(path)}"


@pytest.mark.parametrize("path", CODE_FILES, ids=_rel)
def test_no_third_party_library_import(path: Path) -> None:
    code = _code(path)
    specs = re.findall(r"""(?:\bfrom\s+|\bimport\s*\(?\s*)["']([^"']+)["']""", code)
    for spec in specs:
        assert spec.startswith(("./", "../", "node:")), f"{spec} in {_rel(path)}"
        if spec.startswith("node:"):
            assert path.parent.name == "tools", f"{spec} in {_rel(path)}"
    assert not re.search(r"\brequire\s*\(", code)


def test_ui_pages_load_only_local_files() -> None:
    for path in CODE_FILES:
        if path.suffix != ".html":
            continue
        code = _code(path)
        for target in re.findall(r"""(?:src|href)=["']([^"']*)["']""", code):
            assert not re.match(r"[a-z]+:", target, re.IGNORECASE), f"{target} in {_rel(path)}"
            assert not target.startswith("//")
            if target.startswith("#"):
                continue
            resolved = (path.parent / target).resolve()
            assert resolved.is_file(), f"{target} in {_rel(path)}"
    assert not list(EXT.rglob("*.min.js"))
    assert not list(EXT.rglob("node_modules"))


@pytest.mark.parametrize("path", SHIPPED_CODE, ids=_rel)
def test_network_calls_reach_only_the_app_address(path: Path) -> None:
    code = _code(path)
    for banned in (r"XMLHttpRequest", r"WebSocket", r"sendBeacon", r"EventSource", r"RTCPeerConnection"):
        assert not re.search(banned, code), f"{banned} in {_rel(path)}"
    for call in re.finditer(r"\bfetch\s*\(([^)]*)\)?", code):
        target = call.group(1)
        assert target.lstrip().startswith(("`${APP_BASE}", "chrome.runtime.getURL(")), f"{target} in {_rel(path)}"
    for url in re.findall(r"""["'`](https?://[^"'`]*)""", code):
        assert url.startswith("http://127.0.0.1:") or url.startswith("https://${"), f"{url} in {_rel(path)}"


def test_app_base_is_the_loopback_address() -> None:
    code = _code(EXT / "background" / "service_worker.js")
    bases = re.findall(r"""const\s+APP_BASE\s*=\s*["']([^"']+)["']""", code)
    assert bases == ["http://127.0.0.1:5000"]


def test_only_the_service_worker_calls_the_network_with_fetch() -> None:
    for path in SHIPPED_CODE:
        code = _code(path)
        if _rel(path) == "background/service_worker.js":
            assert re.search(r"\bfetch\s*\(", code)
        elif _rel(path) != "ui/page_support.js":
            assert not re.search(r"\bfetch\s*\(", code), _rel(path)


def test_worker_storage_writes_hold_no_site_address_or_title() -> None:
    code = _code(EXT / "background" / "service_worker.js")
    banned_keys = r"\b(url|title|href|hostname|host|origin|site|domain|favIconUrl|pendingUrl)\b"
    for match in re.finditer(r"saveState\(\s*(\{[^;]*?\})\s*\)", code):
        assert not re.search(banned_keys, match.group(1)), match.group(0)
    for match in re.finditer(r"storage\.local\.set\(([^;]*?)\)\s*;", code):
        assert not re.search(banned_keys, match.group(1)), match.group(0)
    assert not re.search(r"pending\.push\([^;]*\b(url|title|hostname)\b", code)
    assert not re.search(r"open_items\[[^\]]*\]\s*=\s*\{[^}]*\b(url|title|hostname)\b", code)


def test_the_address_of_a_tab_is_read_in_one_place_only() -> None:
    code = _code(EXT / "background" / "service_worker.js")
    assert len(re.findall(r"\btab\.url\b", code)) == 2
    for path in SHIPPED_CODE:
        if _rel(path) != "background/service_worker.js":
            assert not re.search(r"\btab\.(url|title)\b|location\.href|document\.URL", _code(path)), _rel(path)


def test_no_extension_source_sends_or_sets_task_expectation() -> None:
    for path in CODE_FILES:
        assert "task_expectation" not in _code(path), _rel(path)
    assert "task_expectation" not in (EXT / "manifest.json").read_text(encoding="utf-8")


def test_strings_file_is_the_only_fixed_text_and_every_entry_is_pending() -> None:
    data = json.loads((EXT / "text" / "strings.json").read_text(encoding="utf-8"))
    entries = data["entries"]
    assert entries
    for key, entry in entries.items():
        assert entry["status"] in ("pending", "approved"), key
    assert [p.name for p in (EXT / "text").iterdir()] == ["strings.json"]


@pytest.mark.parametrize("path", [p for p in CODE_FILES if p.suffix == ".html"], ids=_rel)
def test_html_pages_hold_no_fixed_wording(path: Path) -> None:
    code = _code(path)
    code = re.sub(r"<(script|style)\b.*?</\1>", "", code, flags=re.DOTALL)
    body = re.sub(r"<[^>]*>", " ", code)
    words = [w for w in body.split() if re.search(r"\w", w)]
    assert not words, f"fixed text in {_rel(path)}: {words[:5]}"


def test_no_brand_artwork_or_mascot() -> None:
    names = [p.name for p in EXT.rglob("*") if p.is_file()]
    for name in names:
        assert "kiro" not in name.lower()
    for path in list(CODE_FILES) + [EXT / "ui" / "pages.css", EXT / "manifest.json"]:
        text = path.read_text(encoding="utf-8").lower()
        assert "kiro" not in text, _rel(path)
        assert "mascot" not in _code(path).lower() or path.suffix == ".css"
    assert not list(EXT.rglob("*.svg"))
    images = {p.name for p in EXT.rglob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}}
    assert images == {f"icon-{s}.png" for s in (16, 32, 48, 128)}
