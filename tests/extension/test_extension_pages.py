"""Extension pages (live-activity-recorder, task 13.8): text keys, no inline script, fingerprint match."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from annotation_autopsy.watch.formats import ServiceEntry, ServiceList
from annotation_autopsy.watch.observations import service_list_sha256

ROOT = Path(__file__).resolve().parents[2] / "extension" / "live-recorder"
PAGE_DIRS = ("popup", "options", "notice")
BANNED = ("cheating", "suspect", "violation")
KEY = re.compile(r"""(?:data-text(?:-label)?="|\btext\(")([a-z_]+\.[a-z_]+)""")


def _page_files(suffixes: tuple[str, ...]) -> list[Path]:
    return [p for d in PAGE_DIRS for p in (ROOT / d).iterdir() if p.suffix in suffixes]


def test_every_text_key_used_by_the_pages_exists() -> None:
    entries = json.loads((ROOT / "text" / "strings.json").read_text(encoding="utf-8"))["entries"]
    used: set[str] = set()
    for path in _page_files((".html", ".js")):
        used.update(KEY.findall(path.read_text(encoding="utf-8")))
    assert used
    assert used <= set(entries), sorted(used - set(entries))


def test_pages_have_no_inline_script_and_no_remote_source() -> None:
    for path in _page_files((".html",)):
        html = path.read_text(encoding="utf-8")
        for tag in re.findall(r"<script\b[^>]*>", html):
            assert "src=" in tag, path.name
        assert not re.search(r"\son\w+\s*=", html), path.name
        assert "http://" not in html and "https://" not in html, path.name


def test_pages_use_no_banned_word() -> None:
    for path in _page_files((".html", ".js")):
        assert not any(w in path.read_text(encoding="utf-8").lower() for w in BANNED), path.name


def test_fingerprint_equals_service_list_sha256() -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed; the fingerprint code was not run")
    entries = [
        {"service_id": "chat.example.org", "domain": "chat.example.org", "disclosed_at": "2025-01-02T03:04:05Z"},
        {"service_id": "ai.example.com", "domain": "ai.example.com", "disclosed_at": "2025-01-03T03:04:05Z"},
    ]
    script = (
        "const m = await import(process.argv[1]);"
        "console.log(await m.fingerprint(JSON.parse(process.argv[2])));"
    )
    module = (ROOT / "options" / "service_list.js").as_uri()
    done = subprocess.run(
        [node, "--input-type=module", "-e", script, module, json.dumps(entries)],
        capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
    )
    assert done.returncode == 0, done.stderr
    service_list = ServiceList(
        format_id="annotation-autopsy-watch-service-list", format_version="1.0", list_version="list-1",
        published_at="2025-01-03T03:04:05Z", list_sha256="0" * 64,
        entries=[ServiceEntry(**e) for e in entries],
    )
    assert done.stdout.strip() == service_list_sha256(service_list)
