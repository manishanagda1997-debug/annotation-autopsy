"""Task 11.1: network and import boundary of the live recorder.

Validates: Requirements 14.5, 17.1, 17.4, 17.5. Made-up data only.
"""
from __future__ import annotations

import ast
import socket
from pathlib import Path

import pytest

from annotation_autopsy.app.live.receiver import PATH_EVENT
from tests.app.live.receiver_helpers import REPO, SESSION_REF, SHA, focus, make_rig, paste, service

LIVE_DIR = REPO / "src" / "annotation_autopsy" / "app" / "live"
LIVE_FILES = sorted(LIVE_DIR.glob("*.py"))

# Network clients, model providers and server frameworks the live code must not import.
FORBIDDEN_EXTERNAL = {
    "socket", "socketserver", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "websocket",
    "websockets", "ftplib", "smtplib", "telnetlib", "ssl", "asyncio", "grpc",
    "openai", "anthropic", "google", "groq", "ollama", "mistralai", "cohere", "litellm", "langchain",
}
# Stage 4 (model answers), Stage 5 (patterns), engine, evaluation and research code.
FORBIDDEN_INTERNAL = {
    "engine", "patterns", "model_answers", "rubric_eval", "evaluation", "research", "simulation", "timing",
    "reference", "evidence",
}
# Stage 6 modules that detect, match or report patterns.
FORBIDDEN_WATCH = {"patterns", "model_match", "report", "review", "coverage", "input"}


def _imports(path: Path) -> list[str]:
    """Dotted names imported by a file, with relative imports resolved against the live package."""
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = ["annotation_autopsy", "app", "live"][: 3 - (node.level - 1)]
                base = ".".join(parts + ([base] if base else []))
            names.append(base)
            names += [f"{base}.{alias.name}" for alias in node.names]
    return names


def _violations(path: Path) -> list[str]:
    bad: list[str] = []
    for name in _imports(path):
        parts = name.split(".")
        if parts[0] in FORBIDDEN_EXTERNAL:
            bad.append(name)
        elif parts[0] == "annotation_autopsy" and len(parts) > 1:
            if parts[1] in FORBIDDEN_INTERNAL:
                bad.append(name)
            elif parts[1] == "watch" and len(parts) > 2 and parts[2] in FORBIDDEN_WATCH:
                bad.append(name)
    return bad


def test_live_package_has_files_to_check() -> None:
    assert {p.name for p in LIVE_FILES} >= {"receiver.py", "session.py", "store.py", "translate.py"}


@pytest.mark.parametrize("path", LIVE_FILES, ids=lambda p: p.name)
def test_live_module_imports_no_engine_pattern_provider_network_or_detector(path: Path) -> None:
    assert _violations(path) == []


def test_import_check_detects_a_forbidden_import(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text(
        "import requests\nfrom annotation_autopsy.watch.patterns import x\n"
        "from annotation_autopsy.engine import y\nfrom annotation_autopsy.watch.formats import ok\n",
        encoding="utf-8",
    )
    assert sorted(_violations(sample)) == [
        "annotation_autopsy.engine", "annotation_autopsy.engine.y",
        "annotation_autopsy.watch.patterns", "annotation_autopsy.watch.patterns.x", "requests",
    ]


def test_handling_events_opens_no_outbound_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    def record(*args: object, **kwargs: object) -> None:
        calls.append(args)
        raise AssertionError("an outbound connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", record)
    monkeypatch.setattr(socket.socket, "connect_ex", record)
    monkeypatch.setattr(socket, "create_connection", record)
    monkeypatch.setattr(socket, "getaddrinfo", record)
    monkeypatch.setattr(socket, "gethostbyname", record)

    rig = make_rig(tmp_path)
    rig.receiver.registry(SESSION_REF).register("v1", SHA)
    statuses = [
        rig.post(focus("e1"), path=PATH_EVENT).status,
        rig.post(service("e2"), path=PATH_EVENT).status,
        rig.post(paste("e3"), path=PATH_EVENT).status,
        rig.post(focus("e1"), path=PATH_EVENT).status,  # duplicate
        rig.post({"kind": "focus_interval"}, path=PATH_EVENT).status,  # refused
    ]
    assert statuses[:4] == [200, 200, 200, 200] and statuses[4] >= 400
    assert calls == []


def test_requirements_files_add_no_dependency_and_name_no_node() -> None:
    required = (REPO / "requirements.txt").read_text(encoding="utf-8")
    locked = (REPO / "requirements-lock.txt").read_text(encoding="utf-8")
    pinned = {line.split("==")[0].strip().lower() for line in required.splitlines() if "==" in line}
    assert pinned == {"pandas", "pytest", "hypothesis", "pydantic", "flask", "jinja2", "werkzeug", "pyarrow",
                      "coverage"}
    for text in (required, locked):
        names = {line.split("==")[0].strip().lower() for line in text.splitlines() if "==" in line}
        assert not {n for n in names if n.startswith(("node", "npm", "yarn", "pnpm"))}
        assert "node.js" not in text.lower() and "nodejs" not in text.lower()
