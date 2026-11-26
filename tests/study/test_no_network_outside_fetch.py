"""Static scan: network access only in the three approved scripts (R15.2).

Strict AST scan of ``src/``, ``scripts/`` and ``tests/`` (see ``tests/support/network_scan.py``).
Only ``scripts/download_dices.py`` (the Stage 1 DICES downloader), ``scripts/fetch_study.py`` and
``scripts/model_transport.py`` (the Stage 4 provider transport) may import ``urllib.request`` or
call ``urlopen``. The planted-violation tests prove the scan catches each form.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.network_scan import (
    FETCH_STUDY_IMPORTERS,
    NETWORK_IMPORT_ALLOWED_TESTS,
    URLLIB_REQUEST_ALLOWED_FILES,
    Finding,
    scan_source,
    scan_tree,
    violations,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_SCRIPTS = ("src", "scripts")
ALL_FOLDERS = ("src", "scripts", "tests")


def bad(source: str, rel: str = "src/annotation_autopsy/planted.py") -> list[str]:
    return violations(rel, scan_source(source))


# ------------------------------------------------------------------ the real repository


def test_src_and_scripts_have_no_network_use_beyond_the_three_approved_scripts() -> None:
    tree = scan_tree(REPO_ROOT, SRC_SCRIPTS)
    assert tree  # the scan really found files
    problems = [p for rel, found in tree.items() for p in violations(rel, found)]
    assert problems == []


def test_tests_import_no_network_library_beyond_the_listed_files() -> None:
    tree = scan_tree(REPO_ROOT, ("tests",))
    assert tree
    problems = [p for rel, found in tree.items() for p in violations(rel, found)]
    assert problems == []


def test_allowed_test_list_has_no_unneeded_entry() -> None:
    tree = scan_tree(REPO_ROOT, ("tests",))
    needing = {
        rel for rel, found in tree.items() if any(f.kind in ("import", "use", "call") for f in found)
    }
    assert needing == set(NETWORK_IMPORT_ALLOWED_TESTS)


def test_only_three_scripts_import_urllib_request() -> None:
    tree = scan_tree(REPO_ROOT, ("scripts",))
    importers = {
        rel
        for rel, found in tree.items()
        if any(f.kind == "import" and f.name == "urllib.request" for f in found)
    }
    assert importers == set(URLLIB_REQUEST_ALLOWED_FILES)
    assert {
        "scripts/download_dices.py",
        "scripts/fetch_study.py",
        "scripts/model_transport.py",
    } == set(URLLIB_REQUEST_ALLOWED_FILES)


def test_no_src_file_calls_urlopen_or_imports_urllib_request() -> None:
    tree = scan_tree(REPO_ROOT, ("src",))
    assert [rel for rel, found in tree.items() if any(f.name in ("urlopen", "urllib.request") for f in found)] == []


def test_only_the_two_study_scripts_may_import_fetch_study() -> None:
    tree = scan_tree(REPO_ROOT, SRC_SCRIPTS)
    importers = {rel for rel, found in tree.items() if any(f.kind == "fetch_study" for f in found)}
    assert importers <= set(FETCH_STUDY_IMPORTERS)


def test_existing_local_git_calls_pass_the_scan() -> None:
    found = scan_tree(REPO_ROOT, ("src",))["src/annotation_autopsy/ingest/identity.py"]
    assert not [f for f in found if f.kind == "command"]


# ------------------------------------------------------------------ planted violations


@pytest.mark.parametrize(
    "source",
    [
        "import requests",
        "from urllib import request",
        "import urllib.request",
        "from urllib.request import urlopen",
        "import socket as s",
        "from socket import create_connection",
        "import http.client",
        "from http import client",
        "from xmlrpc import client",
        "import ssl, ftplib",
        "from . import socket",
        "import importlib\nimportlib.import_module('http.client')",
        "from importlib import import_module as im\nim('requests')",
        "__import__('socket')",
        "import socket\nsocket.create_connection(('h', 1))",
        "socket.create_connection(('h', 1))",
        "x = lib.urlopen('https://h/')",
        "loop.getaddrinfo('h', 1)",
        "import asyncio\nasyncio.open_connection('h', 1)",
        "from asyncio import start_server",
        "import urllib\nurllib.request.urlopen('https://h/')",
        "import webbrowser\nwebbrowser.open('https://h/')",
        "import httpx, aiohttp, websockets, paramiko, pycurl, urllib3",
    ],
)
def test_planted_network_use_is_caught(source: str) -> None:
    assert bad(source), source
    assert bad(source, "scripts/other_script.py"), source


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess\nsubprocess.run(['curl', 'https://h/'])",
        "import os\nos.system('wget https://h/f')",
        "import subprocess\nsubprocess.run(['git', 'clone', 'https://h/r'])",
        "import subprocess\nsubprocess.run('git fetch origin', shell=True)",
        "import subprocess\nsubprocess.run(['git', 'pull'])",
        "import subprocess\nsubprocess.run(['git', '-C', 'x', 'push'])",
        "import subprocess\nsubprocess.run(['git', 'ls-remote', 'u'])",
        "import subprocess\nsubprocess.run(['git', 'remote', 'update'])",
        "import subprocess\nsubprocess.run(['git', 'submodule', 'update'])",
        "from subprocess import run\nrun(['pip', 'install', 'x'])",
        "import subprocess as sp\nsp.Popen(['C:/tools/Curl.exe', 'u'])",
        "import subprocess\nsubprocess.check_output([sys.executable, '-m', 'pip', 'install', 'x'])",
        "import os\nos.popen('Invoke-WebRequest https://h/')",
        "import os\nos.execvp('ssh', ['ssh', 'h'])",
        "import os\nos.spawnlp(os.P_WAIT, 'nslookup', 'nslookup', 'h')",
        "import subprocess\nsubprocess.run(f'iwr {url}', shell=True)",
        "import subprocess\nsubprocess.run('npm install')",
        "import subprocess\nsubprocess.run(['ping', '-n', '1', 'h'])",
    ],
)
def test_planted_network_command_is_caught(source: str) -> None:
    for rel in ("src/annotation_autopsy/planted.py", "scripts/fetch_study.py", "tests/test_planted.py"):
        assert bad(source, rel), (rel, source)


def test_urlopen_in_a_non_allowed_file_is_caught_but_allowed_in_the_three_scripts() -> None:
    source = "import urllib.request\nurllib.request.urlopen('https://h/')"
    assert bad(source, "src/annotation_autopsy/x.py")
    assert bad(source, "scripts/pin_study.py")
    for rel in URLLIB_REQUEST_ALLOWED_FILES:
        assert bad(source, rel) == []


def test_other_network_modules_are_not_allowed_even_in_the_three_scripts() -> None:
    for rel in URLLIB_REQUEST_ALLOWED_FILES:
        assert bad("import socket", rel)
        assert bad("import http.client", rel)


@pytest.mark.parametrize(
    "source",
    [
        "import urllib.parse\nurllib.parse.urlsplit('https://h/')",
        "from urllib.parse import parse_qsl, urlsplit",
        "import urllib.error",
        "import subprocess\nsubprocess.run(['git', *args], check=True)",
        "import subprocess\nsubprocess.run(['git', 'rev-parse', 'HEAD'])",
        "import subprocess\nsubprocess.run(['git', 'status', '--porcelain'])",
        "import subprocess\nsubprocess.run(['git', '-C', 'x', 'diff'])",
        "import subprocess\nsubprocess.run('git log -1', shell=True)",
        "import subprocess\nsubprocess.run([sys.executable, '-m', 'pytest', '-q'])",
        "import os\nos.system('echo hi')",
        "import importlib\nimportlib.import_module('json')",
        "import asyncio\nasyncio.run(main())",
        "import socketserver_like",
    ],
)
def test_local_calls_and_urllib_parse_do_not_trigger(source: str) -> None:
    assert bad(source) == []


def test_import_of_fetch_study_is_limited_to_the_two_study_scripts() -> None:
    forms = ["import fetch_study", "from fetch_study import default_fetch", "from scripts import fetch_study",
             "import importlib\nimportlib.import_module('fetch_study')"]
    for source in forms:
        assert bad(source, "src/annotation_autopsy/x.py")
        assert bad(source, "scripts/other.py")
        for rel in FETCH_STUDY_IMPORTERS:
            assert bad(source, rel) == []


def test_findings_carry_the_line_number() -> None:
    found = scan_source("x = 1\nimport requests\n")
    assert found == [Finding("import", "requests", 2)]


def test_a_planted_file_in_a_temporary_tree_is_found_by_scan_tree(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "ok.py").write_text("import json\n", encoding="utf-8")
    (tmp_path / "src" / "bad.py").write_text("import requests\n", encoding="utf-8")
    tree = scan_tree(tmp_path, ("src",))
    assert violations("src/ok.py", tree["src/ok.py"]) == []
    assert violations("src/bad.py", tree["src/bad.py"]) == ["src/bad.py:1: import requests"]
