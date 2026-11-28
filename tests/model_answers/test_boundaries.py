"""Boundary scans and the key scan of Stage 4 (Requirements 3, 5 and 10; P17, P23).

The scans read syntax trees, not behaviour. They see an import written in the source and not a module name
built at run time. The runtime protection is the canary tests and the fake providers of later tasks.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.config import ProvidersFile
from tests.support import network_scan, study_scans

PACKAGE = "src/annotation_autopsy/model_answers"
PACKAGE_MODULE = "annotation_autopsy.model_answers"
REQUESTS_FOLDER = f"{PACKAGE}/requests"
KEY_READER = f"{PACKAGE}/case_inputs.py"
COMPARE_PREFIX = f"{PACKAGE_MODULE}.compare"
TABLE_READERS: tuple[str, ...] = (
    "csv", "pandas", "numpy", "pyarrow", "annotation_autopsy.ingest.study.tables", "annotation_autopsy.ingest.study.parquet",
    "annotation_autopsy.ingest.loader", "annotation_autopsy.ingest.study.loader",
    "annotation_autopsy.reference", "annotation_autopsy.research",
)
NEAR_MISS_PATHS: tuple[str, ...] = (
    "scripts/model_transport_x.py",
    "scripts/model_transport_.py",
    "scripts/sub/model_transport.py",
    "scripts/run_model_answers.py",
    "scripts/compare_model_answers.py",
    f"{PACKAGE}/model_transport.py",
    f"{PACKAGE}/providers/openai_rest.py",
    f"{PACKAGE}/providers/google_rest.py",
    f"{PACKAGE}/providers/anthropic_rest.py",
    f"{PACKAGE}/requests/builders.py",
    "src/model_transport.py",
)


def _plant(root: Path, rel: str, text: str) -> Path:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def _imports(path: Path) -> set[str]:
    """Absolute names imported by a file, including each ``from x import y`` as ``x.y``."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(node.module)
            found |= {f"{node.module}.{a.name}" for a in node.names}
    return found


def _module_file(root: Path, name: str) -> Path | None:
    base = root / "src" / Path(*name.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _starts(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def request_side_violations(root: Path) -> list[str]:
    """Imports that the request-building modules must not make, followed through the package.

    The scan starts at every module of ``requests/`` and follows imports of other modules of the package,
    except the Key_Join step ``case_inputs.py``, which alone may read tables.
    """
    start = sorted((root / REQUESTS_FOLDER).glob("*.py"))
    seen: set[Path] = set()
    problems: list[str] = []
    queue = list(start)
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        rel = path.relative_to(root).as_posix()
        for name in sorted(_imports(path)):
            if _starts(name, (COMPARE_PREFIX,)):
                problems.append(f"{rel} imports the comparison module {name}")
            elif _starts(name, TABLE_READERS):
                problems.append(f"{rel} imports the table reader {name}")
            elif _starts(name, (PACKAGE_MODULE,)):
                target = _module_file(root, name)
                if target is not None and target.relative_to(root).as_posix() != KEY_READER:
                    queue.append(target)
    return sorted(set(problems))


# ---------------------------------------------------------------- P17: request side


def test_request_modules_import_no_comparison_module_and_no_table_reader() -> None:
    assert (REPO_ROOT / REQUESTS_FOLDER / "builders.py").is_file() and (REPO_ROOT / REQUESTS_FOLDER / "render.py").is_file()
    assert request_side_violations(REPO_ROOT) == []


@pytest.mark.parametrize(
    "line",
    [
        "import csv",
        "import pandas as pd",
        "from annotation_autopsy.ingest.study.tables import read_table",
        "from annotation_autopsy.ingest.study.parquet import read_parquet_records",
        "from annotation_autopsy.model_answers.compare import metrics",
        "import annotation_autopsy.model_answers.compare.report",
        "from annotation_autopsy.reference import peer",
    ],
)
def test_the_request_scan_flags_a_planted_import(tmp_path: Path, line: str) -> None:
    _plant(tmp_path, f"{REQUESTS_FOLDER}/planted.py", line + "\n")
    assert request_side_violations(tmp_path) != []


def test_the_request_scan_follows_an_import_of_another_package_module(tmp_path: Path) -> None:
    _plant(tmp_path, f"{REQUESTS_FOLDER}/builders.py", "from annotation_autopsy.model_answers import helper\n")
    _plant(tmp_path, f"{PACKAGE}/helper.py", "import csv\n")
    _plant(tmp_path, f"{PACKAGE}/__init__.py", "")
    assert request_side_violations(tmp_path) != []


def test_the_request_scan_allows_the_key_join_step_alone(tmp_path: Path) -> None:
    _plant(tmp_path, f"{REQUESTS_FOLDER}/builders.py", "from annotation_autopsy.model_answers.case_inputs import CaseInput\n")
    _plant(tmp_path, KEY_READER, "import csv\n")
    assert request_side_violations(tmp_path) == []


def test_only_the_key_join_step_and_the_human_evidence_reader_read_tables_in_the_package() -> None:
    """The Key_Join step is the only request-side reader; the comparison reads the human evidence in one module."""
    readers = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for p in (REPO_ROOT / PACKAGE).rglob("*.py")
        if "__pycache__" not in p.parts and any(_starts(n, ("csv", "pandas", "pyarrow")) for n in _imports(p))
    )
    assert readers == sorted([KEY_READER, f"{PACKAGE}/compare/humans.py"])


# ---------------------------------------------------------------- network modules


def test_no_stage_4_source_file_imports_a_network_module() -> None:
    findings = network_scan.scan_tree(REPO_ROOT, [PACKAGE])
    assert {rel: found for rel, found in findings.items() if found} == {}
    assert study_scans.scan_network_imports(REPO_ROOT) == []


@pytest.mark.parametrize("rel", NEAR_MISS_PATHS)
def test_both_scans_flag_urllib_request_at_any_other_stage_4_path(tmp_path: Path, rel: str) -> None:
    path = _plant(tmp_path, rel, "import urllib.request\n")
    assert rel in {v.module for v in study_scans.scan_network_imports(tmp_path)}
    assert network_scan.violations(rel, network_scan.scan_file(path)) != []


TRANSPORT = "scripts/model_transport.py"


@pytest.mark.parametrize("text", ["import urllib.request\n", "import urllib.error\nimport urllib.request\n", "from urllib.request import urlopen\n"])
def test_both_scans_accept_urllib_at_exactly_the_transport_script(tmp_path: Path, text: str) -> None:
    path = _plant(tmp_path, TRANSPORT, text)
    assert TRANSPORT not in {v.module for v in study_scans.scan_network_imports(tmp_path)}
    assert network_scan.violations(TRANSPORT, network_scan.scan_file(path)) == []


@pytest.mark.parametrize("module", ["ssl", "socket", "http.client"])
def test_ssl_socket_and_http_client_are_still_flagged_at_the_transport_script(tmp_path: Path, module: str) -> None:
    path = _plant(tmp_path, TRANSPORT, f"import urllib.request\nimport {module}\n")
    assert TRANSPORT in {v.module for v in study_scans.scan_network_imports(tmp_path)}
    assert network_scan.violations(TRANSPORT, network_scan.scan_file(path)) != []


def test_the_allow_lists_name_the_transport_script_exactly_and_use_no_wildcard_or_folder() -> None:
    for entries in (study_scans.NETWORK_ALLOWED_FILES, network_scan.URLLIB_REQUEST_ALLOWED_FILES):
        assert TRANSPORT in entries and entries.count(TRANSPORT) == 1
        assert all(e.endswith(".py") and "*" not in e and e.startswith("scripts/") and e.count("/") == 1 for e in entries)
        assert len(entries) == 3


def test_the_transport_script_exists_and_is_the_only_stage_4_module_that_imports_urllib_request() -> None:
    assert (REPO_ROOT / TRANSPORT).is_file()
    importers = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for folder in ("src", "scripts")
        for p in (REPO_ROOT / folder).rglob("*.py")
        if "urllib.request" in _imports(p) and ("model_answers" in p.parts or p.name == "model_transport.py")
    )
    assert importers == [TRANSPORT]
    findings = network_scan.scan_tree(REPO_ROOT, ["scripts"])
    assert network_scan.violations(TRANSPORT, findings[TRANSPORT]) == []


@pytest.mark.parametrize("module", ["ssl", "socket", "http.client"])
@pytest.mark.parametrize("rel", ["scripts/model_transport_x.py", f"{PACKAGE}/providers/openai_rest.py", "scripts/run_model_answers.py"])
def test_ssl_socket_and_http_client_are_flagged_at_stage_4_paths(tmp_path: Path, rel: str, module: str) -> None:
    path = _plant(tmp_path, rel, f"import {module}\n")
    assert rel in {v.module for v in study_scans.scan_network_imports(tmp_path)}
    assert network_scan.violations(rel, network_scan.scan_file(path)) != []


def test_no_file_imports_ssl_socket_or_http_client_in_src_or_scripts() -> None:
    offenders = [
        rel
        for rel, path in study_scans.code_files(REPO_ROOT, study_scans.SRC_AND_SCRIPTS)
        if any(study_scans._under(n, study_scans.NETWORK_NEVER) for n in study_scans._imports(REPO_ROOT, path))
    ]
    assert offenders == []


# ---------------------------------------------------------------- keys (R3.6, P23)


def _key_names() -> list[str]:
    path = REPO_ROOT / "data" / "model_answers" / "providers.json"
    return [p.key_env for p in ProvidersFile.model_validate(json.loads(path.read_text(encoding="utf-8"))).providers]


def test_no_source_file_contains_a_key_variable_name_or_the_env_file_name() -> None:
    names = _key_names()
    assert len(names) == 4
    for folder in ("src", "scripts"):
        for path in (REPO_ROOT / folder).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert [n for n in names if n in text] == [], path
            assert ".env" not in text.replace("os.environ", ""), path
    assert study_scans.scan_env_and_keys(REPO_ROOT) == []


SECRET_FORMS: dict[str, str] = {
    "openai_value": 'KEY = "sk-' + "A1b2C3d4" * 4 + '"\n',
    "google_value": 'KEY = "AIza' + "Ab1_" * 9 + '"\n',
    "assigned_value": 'api_key = "' + "Zz9-" * 6 + '"\n',
    "key_name": 'NAME = "SOME_PROVIDER_API_KEY"\n',
    "env_file": 'PATH = ".env"\n',
    "dotenv": "import dotenv\n",
}
SECRET_PLACES: tuple[str, ...] = (
    f"{PACKAGE}/planted.py",
    f"{PACKAGE}/requests/planted.py",
    f"{PACKAGE}/providers/planted.py",
    f"{PACKAGE}/compare/planted.py",
    "src/annotation_autopsy/planted.py",
    "scripts/planted.py",
    "scripts/model_transport.py",
    "scripts/run_model_answers.py",
)


@pytest.mark.parametrize("place", SECRET_PLACES)
@pytest.mark.parametrize("form", SECRET_FORMS)
def test_the_unchanged_key_scan_reports_a_secret_planted_anywhere_under_src_and_scripts(tmp_path: Path, place: str, form: str) -> None:
    _plant(tmp_path, place, SECRET_FORMS[form])
    assert place in {v.module for v in study_scans.scan_env_and_keys(tmp_path)}


def test_the_key_scan_stays_quiet_on_ordinary_text(tmp_path: Path) -> None:
    _plant(tmp_path, f"{PACKAGE}/ok.py", 'NAME = ".environment"\nTEXT = "a secret value"\napi_key = None\n')
    assert study_scans.scan_env_and_keys(tmp_path) == []


def test_providers_file_holds_names_and_no_value() -> None:
    document = json.loads((REPO_ROOT / "data" / "model_answers" / "providers.json").read_text(encoding="utf-8"))
    for entry in document["providers"]:
        assert set(entry) == {"provider", "key_env"}
        assert entry["key_env"] == entry["key_env"].upper() and " " not in entry["key_env"]
        assert not entry["key_env"].startswith(("sk-", "AIza"))


# ---------------------------------------------------------------- templates hold no dataset text


TEMPLATE_FILES = sorted((REPO_ROOT / "data" / "model_answers" / "prompts").rglob("v1.txt"))


def test_four_templates_exist() -> None:
    assert sorted(p.parent.name for p in TEMPLATE_FILES) == ["emotion_labels", "pair_judgement", "safety_rating", "survey_answers"]


@pytest.mark.parametrize("path", TEMPLATE_FILES, ids=lambda p: p.parent.name)
def test_a_template_holds_instructions_and_placeholders_only(path: Path) -> None:
    """A proxy for "no dataset text": short, no quotation marks, no JSON example, no digits, every brace a placeholder."""
    text = path.read_text(encoding="utf-8")
    assert len(text) < 2500
    assert '"' not in text and "```" not in text and "[" not in text and not any(ch.isdigit() for ch in text.replace("400", ""))
    assert all(len(line) < 500 for line in text.splitlines())


@pytest.mark.parametrize("path", TEMPLATE_FILES, ids=lambda p: p.parent.name)
def test_a_template_has_no_canary_or_fixture_text(path: Path, tmp_path: Path) -> None:
    from tests.model_answers.canary_fixture import build_canary_root

    text = path.read_text(encoding="utf-8")
    assert [c for c in build_canary_root(tmp_path) if c in text] == []
    for fixture_text in ("Fictional comment", "Please plan trip", "USER: hello", "BOT: reply"):
        assert fixture_text not in text
