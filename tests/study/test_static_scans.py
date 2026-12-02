"""Static scans of design C14 (task 9.5; R5.10, R7, R12.27, R13.14, R15.1 to R15.12, R19.1, R23.18, R23.23, R23.29, R3.40).

Each scan runs on the real repository and on planted violations in a temporary tree, so a scan that
silently finds nothing fails its self-test. All scans are syntax-tree or text scans: a module name, path
or environment name built at run time is not seen, and runtime tests cover that gap (as for DICES).
The scans live in ``tests/support/study_scans.py``. This file imports no network library.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from tests.support import study_scans as scans
from tests.support.separation import Violation

REPO_ROOT = Path(__file__).resolve().parents[2]
PKG = "src/annotation_autopsy"
STUDY = f"{PKG}/ingest/study"
HELD_OUT = "autopsy" + "-heldout"  # built from two parts so this file does not name the folder

Scan = Callable[[Path], list[Violation]]


def plant(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def paths_of(found: list[Violation]) -> set[str]:
    return {v.module for v in found}


def assert_flags(scan: Scan, tmp_path: Path, rel: str, text: str) -> None:
    assert paths_of(scan(plant(tmp_path, {rel: text}))) == {rel}


def assert_clean(scan: Scan, tmp_path: Path, rel: str, text: str) -> None:
    assert scan(plant(tmp_path, {rel: text})) == []


# ------------------------------------------------------------------ the real repository


@pytest.mark.parametrize(
    "scan",
    [
        scans.scan_network_imports, scans.scan_urllib_in_tests, scans.scan_urltext, scans.scan_ai_libraries,
        scans.scan_env_and_keys, scans.scan_held_out_name, scans.scan_image_libraries,
        scans.scan_archive_libraries, scans.scan_generation_records, scans.scan_simulator_isolation,
        scans.scan_video_import, scans.scan_timing_columns, scans.scan_governed_writers,
        scans.scan_no_raw_dir_option, scans.scan_script_orders,
    ],
    ids=lambda scan: scan.__name__,
)
def test_real_repository_passes_each_scan(scan: Scan) -> None:
    assert scan(REPO_ROOT) == []


def test_real_repository_has_files_for_the_scans_to_read() -> None:
    assert len(scans.code_files(REPO_ROOT, ("src",))) > 20
    assert len(scans.code_files(REPO_ROOT, ("scripts",))) >= 8
    assert len(scans.code_files(REPO_ROOT, ("tests",))) > 50
    assert {rel for rel, _ in scans.study_scripts(REPO_ROOT)} >= {
        "scripts/pin_study.py", "scripts/download_study.py", "scripts/load_study.py", "scripts/fetch_study.py",
    }


def importers(folders: tuple[str, ...], *prefixes: str) -> set[str]:
    return {
        rel
        for rel, path in scans.code_files(REPO_ROOT, folders)
        if any(scans._under(n, prefixes) for n in scans._imports(REPO_ROOT, path))
    }


def test_urllib_request_and_error_are_imported_only_in_the_allowed_files() -> None:
    assert importers(("src", "scripts"), "urllib.request", "urllib.error") == {
        "scripts/fetch_study.py", "scripts/download_dices.py", "scripts/model_transport.py",
    }
    assert importers(("tests",), "urllib.request", "urllib.error") <= set(scans.URLLIB_TEST_ALLOWED)
    assert "tests/study/test_fetch_study.py" in importers(("tests",), "urllib.request")


def test_urltext_imports_only_urllib_parse_of_urllib() -> None:
    path = REPO_ROOT / scans.URLTEXT_FILE
    urllib_names = {n for n in scans._imports(REPO_ROOT, path) if n.split(".")[0] == "urllib"}
    assert all(n == "urllib.parse" or n.startswith("urllib.parse.") for n in urllib_names)
    assert "urllib.parse" in urllib_names


def test_ssl_socket_and_http_client_are_imported_nowhere_in_src_or_scripts() -> None:
    assert importers(("src", "scripts"), "ssl", "socket", "http.client") == set()


# ------------------------------------------------------------------ planted violations


@pytest.mark.parametrize(
    ("rel", "text"),
    [
        ("scripts/other.py", "import socket\n"),
        ("scripts/other.py", "import ssl\n"),
        ("scripts/other.py", "from http import client\nimport http.client\n"),
        ("scripts/other.py", "import urllib.request\n"),
        ("scripts/other.py", "from urllib import request\n"),
        ("scripts/other.py", "from urllib import error\nimport urllib.error\n"),
        (f"{PKG}/x.py", "import requests\n"),
        (f"{PKG}/x.py", "from httpx import Client\n"),
        (f"{PKG}/x.py", "import urllib3\n"),
        (f"{PKG}/x.py", "import aiohttp\n"),
        ("scripts/fetch_study.py", "import ssl\n"),
        ("scripts/fetch_study.py", "import socket\n"),
        ("scripts/download_dices.py", "import http.client\n"),
        ("scripts/other.py", "import fetch_study\n"),
        (f"{PKG}/x.py", "from scripts.fetch_study import default_fetch\n"),
    ],
)
def test_network_scan_flags_planted_violations(tmp_path: Path, rel: str, text: str) -> None:
    assert_flags(scans.scan_network_imports, tmp_path, rel, text)


@pytest.mark.parametrize(
    ("rel", "text"),
    [
        ("scripts/fetch_study.py", "import urllib.request\nimport urllib.error\nimport urllib.parse\n"),
        ("scripts/download_dices.py", "import urllib.request\n"),
        ("scripts/pin_study.py", "import fetch_study\nfrom fetch_study import default_fetch\n"),
        ("scripts/download_study.py", "from fetch_study import default_fetch\n"),
        (f"{PKG}/x.py", "from urllib.parse import urlsplit\n"),
        (f"{PKG}/x.py", "import urllib.parse\n"),
    ],
)
def test_network_scan_allows_the_permitted_imports(tmp_path: Path, rel: str, text: str) -> None:
    assert_clean(scans.scan_network_imports, tmp_path, rel, text)


def test_urllib_in_tests_is_flagged_outside_the_two_files(tmp_path: Path) -> None:
    assert_flags(scans.scan_urllib_in_tests, tmp_path, "tests/study/test_other.py", "import urllib.request\n")
    assert_flags(scans.scan_urllib_in_tests, tmp_path / "b", "tests/test_other.py", "import urllib.error\n")
    assert_clean(scans.scan_urllib_in_tests, tmp_path / "c", "tests/study/test_fetch_study.py", "import urllib.request\n")
    assert_clean(scans.scan_urllib_in_tests, tmp_path / "d", "tests/test_download.py", "import urllib.error\n")
    assert_clean(scans.scan_urllib_in_tests, tmp_path / "e", "tests/study/test_other.py", "import urllib.parse\n")


@pytest.mark.parametrize(
    "text",
    [
        "import urllib.request\n",
        "from urllib import request\n",
        "from urllib.error import URLError\n",
        "import urllib\n",
        "import requests\n",
        "from . import paths\n",
        "from annotation_autopsy.ingest import names\n",
        "import pandas\n",
    ],
)
def test_urltext_scan_flags_planted_imports(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_urltext, tmp_path, scans.URLTEXT_FILE, text)


def test_urltext_scan_allows_the_standard_library_and_urllib_parse(tmp_path: Path) -> None:
    text = "from __future__ import annotations\nimport re\nfrom dataclasses import dataclass\nfrom urllib.parse import urlsplit\nfrom urllib import parse\n"
    assert_clean(scans.scan_urltext, tmp_path, scans.URLTEXT_FILE, text)


def test_urltext_scan_reports_a_missing_file(tmp_path: Path) -> None:
    assert paths_of(scans.scan_urltext(tmp_path)) == {scans.URLTEXT_FILE}


@pytest.mark.parametrize(
    "text",
    [
        "import openai\n",
        "from anthropic import Anthropic\n",
        "import google.generativeai as genai\n",
        "from google import genai\n",
        "from google.genai import types\n",
        "import litellm\n",
    ],
)
@pytest.mark.parametrize("rel", [f"{PKG}/x.py", "scripts/x.py", "tests/test_x.py"])
def test_ai_library_scan_flags_planted_imports(tmp_path: Path, rel: str, text: str) -> None:
    assert_flags(scans.scan_ai_libraries, tmp_path, rel, text)


def test_ai_library_scan_ignores_unrelated_google_and_text(tmp_path: Path) -> None:
    assert_clean(scans.scan_ai_libraries, tmp_path, f"{PKG}/x.py", 'import google.protobuf\nNAME = "openai"\n')


@pytest.mark.parametrize(
    "text",
    [
        "import dotenv\n",
        "from dotenv import load_dotenv\n",
        'P = ".env"\n',
        'P = "some/dir/.env"\n',
        'KEY = "OPENAI_API_KEY"\n',
        'KEY = "sk-' + "a" * 24 + '"\n',
        'KEY = "AIza' + "b" * 35 + '"\n',
        'api_key = "' + "c" * 20 + '"\n',
    ],
)
def test_env_and_key_scan_flags_planted_violations(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_env_and_keys, tmp_path, f"{PKG}/x.py", text)


def test_env_and_key_scan_allows_ordinary_text(tmp_path: Path) -> None:
    assert_clean(scans.scan_env_and_keys, tmp_path, f"{PKG}/x.py", 'NAME = ".environment"\nTEXT = "a secret value"\napi_key = None\n')


@pytest.mark.parametrize("rel", [f"{PKG}/x.py", "scripts/x.py", "tests/test_x.py", "data/study_datasets/d/notes.md", "data/samples/d/x.json"])
def test_held_out_scan_flags_the_folder_name_in_any_case(tmp_path: Path, rel: str) -> None:
    assert_flags(scans.scan_held_out_name, tmp_path, rel, f"see ../{HELD_OUT.upper()}/x\n")


def test_held_out_scan_allows_text_without_the_name(tmp_path: Path) -> None:
    assert_clean(scans.scan_held_out_name, tmp_path, f"{PKG}/x.py", 'NAME = "autopsy"\nOTHER = "held-out set"\n')


@pytest.mark.parametrize(
    "text",
    [
        "import PIL\n",
        "from PIL import Image\n",
        "import cv2\n",
        "import imageio.v3\n",
        "from skimage import io\n",
        "import pytesseract\n",
        "import wand.image\n",
        "import pyvips\n",
        "import easyocr\n",
    ],
)
@pytest.mark.parametrize("rel", [f"{PKG}/x.py", "scripts/x.py", "tests/test_x.py"])
def test_image_library_scan_flags_planted_imports_in_the_whole_tree(tmp_path: Path, rel: str, text: str) -> None:
    assert_flags(scans.scan_image_libraries, tmp_path, rel, text)


def test_image_library_scan_allows_names_in_text(tmp_path: Path) -> None:
    assert_clean(scans.scan_image_libraries, tmp_path, "tests/test_x.py", 'LIBS = ("PIL", "cv2")\n')


@pytest.mark.parametrize(
    "text",
    [
        "import zipfile\n",
        "import gzip\n",
        "import bz2\n",
        "import lzma\n",
        "import py7zr\n",
        "import rarfile\n",
        "import tarfile\nimport zlib\n",
        "import tarfile\nwith tarfile.open('x') as t:\n    t.extractall('y')\n",
        "import tarfile\nmember.extract()\n",
        "import shutil\nshutil.unpack_archive('a', 'b')\n",
    ],
)
def test_archive_scan_flags_planted_violations(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_archive_libraries, tmp_path, f"{PKG}/x.py", text)


def test_archive_scan_allows_gzip_and_zlib_in_the_json_reader_only(tmp_path: Path) -> None:
    text = "import gzip\nimport zlib\n"
    assert_clean(scans.scan_archive_libraries, tmp_path / "a", scans.GZIP_STREAM_READER, text)
    assert_flags(scans.scan_archive_libraries, tmp_path / "b", f"{STUDY}/loader.py", text)
    assert_flags(scans.scan_archive_libraries, tmp_path / "c", scans.GZIP_STREAM_READER, "import zipfile\n")
    assert_flags(scans.scan_archive_libraries, tmp_path / "d", scans.GZIP_STREAM_READER, "import lzma\n")


@pytest.mark.parametrize(
    "text",
    ["import gzip as g\n", "from gzip import open as gz_open\n", "from zlib import decompress\n",
     "import os, zlib\n", "def f():\n    import gzip\n    return gzip\n"],
)
def test_archive_scan_catches_every_import_form_of_gzip_and_zlib_outside_the_json_reader(
    tmp_path: Path, text: str
) -> None:
    assert_flags(scans.scan_archive_libraries, tmp_path, f"{STUDY}/loader.py", text)


def test_archive_scan_allows_tarfile_with_extractfile(tmp_path: Path) -> None:
    assert_clean(scans.scan_archive_libraries, tmp_path, f"{STUDY}/archives.py", "import tarfile\nt = tarfile.open('x')\nt.extractfile('a')\n")


@pytest.mark.parametrize("name", scans.RECORD_NAMES)
def test_record_name_scan_flags_a_record_file_name_outside_paths_and_records(tmp_path: Path, name: str) -> None:
    assert_flags(scans.scan_generation_records, tmp_path, f"{STUDY}/other.py", f'FILE = "{name}"\n')
    assert_clean(scans.scan_generation_records, tmp_path / "b", f"{STUDY}/paths.py", f'FILE = "{name}"\n')
    assert_clean(scans.scan_generation_records, tmp_path / "c", f"{STUDY}/records.py", f'FILE = "{name}"\n')


@pytest.mark.parametrize(
    "text",
    [
        "from annotation_autopsy.ingest.study.records import read_record\n",
        "from annotation_autopsy.ingest.study import records\nrecords.read_record(p)\n",
        "def read_record(path): ...\n",
        "x = read_record\n",
    ],
)
def test_read_record_scan_flags_planted_uses(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_generation_records, tmp_path, f"{STUDY}/other.py", text)


def test_read_record_scan_allows_its_three_modules_and_similar_names(tmp_path: Path) -> None:
    for rel in (f"{STUDY}/generation.py", f"{STUDY}/splitting_input.py", f"{STUDY}/records.py"):
        assert_clean(scans.scan_generation_records, tmp_path / Path(rel).stem, rel, "from x import read_record\nread_record(p)\n")
    assert_clean(scans.scan_generation_records, tmp_path / "o", f"{STUDY}/other.py", 'def read_records(): ...\nNAME = "read_record"\nX = "dices350_split_generation_record.json"\n')


@pytest.mark.parametrize(
    "text",
    [
        "from annotation_autopsy.ingest.study.loader import load_study\n",
        "from annotation_autopsy.ingest import loader\n",
        "import annotation_autopsy.reference.cohorts\n",
        "from annotation_autopsy.research import demographics\n",
        'P = "data/raw/dices/x.csv"\n',
        'P = "data\\\\raw\\\\x"\n',
        'P = "data/processed/study/x.csv"\n',
        'P = "data/study_datasets/d/field_mapping.md"\n',
    ],
)
def test_simulator_scan_flags_planted_violations(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_simulator_isolation, tmp_path, f"{PKG}/simulation/generator.py", text)


def test_simulator_scan_allows_independent_code_and_an_absent_folder(tmp_path: Path) -> None:
    assert_clean(scans.scan_simulator_isolation, tmp_path, f"{PKG}/simulation/generator.py", "import random\nfrom annotation_autopsy.simulation import plans\n")
    assert scans.scan_simulator_isolation(tmp_path / "empty") == []
    assert_clean(scans.scan_simulator_isolation, tmp_path / "o", f"{PKG}/ingest/x.py", 'P = "data/raw/x"\n')


@pytest.mark.parametrize(
    "text",
    [
        "import annotation_autopsy.simulation.video\n",
        "from annotation_autopsy.simulation import video\n",
        "from annotation_autopsy.simulation.video import plan\n",
        "from ...simulation import video\n",
    ],
)
def test_video_scan_flags_core_modules_that_import_video(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_video_import, tmp_path, f"{PKG}/ingest/study/x.py", text)


def test_video_scan_allows_the_simulation_package_and_other_simulation_modules(tmp_path: Path) -> None:
    assert_clean(scans.scan_video_import, tmp_path, f"{PKG}/simulation/runner.py", "from annotation_autopsy.simulation import video\n")
    assert_clean(scans.scan_video_import, tmp_path / "b", f"{PKG}/ingest/x.py", "from annotation_autopsy.simulation import plans\n")


@pytest.mark.parametrize("name", ["timing_value", "timing_unit", "timing_meaning", "shared.timing_value"])
def test_timing_column_scan_flags_the_names_outside_three_modules(tmp_path: Path, name: str) -> None:
    assert_flags(scans.scan_timing_columns, tmp_path, f"{STUDY}/other.py", f'COLUMN = "{name}"\n')
    assert_flags(scans.scan_timing_columns, tmp_path / "b", f"{PKG}/reference/x.py", f'row["{name}"]\n')
    for file in ("tables", "loader", "timing"):
        assert_clean(scans.scan_timing_columns, tmp_path / file, f"{STUDY}/{file}.py", f'COLUMN = "{name}"\n')


def test_timing_column_scan_allows_constants_and_docstrings(tmp_path: Path) -> None:
    text = '"""The timing_value column."""\nfrom annotation_autopsy.ingest.study.timing import TIMING_VALUE_FIELD\nx = TIMING_VALUE_FIELD\n'
    assert_clean(scans.scan_timing_columns, tmp_path, f"{STUDY}/other.py", text)


@pytest.mark.parametrize(
    "text",
    [
        'from pathlib import Path\nPath("NOTICE").write_text("x")\n',
        'from pathlib import Path\nPath("README.md").write_text("x")\n',
        'open("README.md", "w").write("x")\n',
        'open("data/study_datasets/d/dataset_record.json", mode="w")\n',
        'from pathlib import Path\n(Path(".") / "docs" / "structure.md").write_bytes(b"x")\n',
        'from pathlib import Path\nPath(".kiro/steering/tech.md").open("a")\n',
        'from pathlib import Path\nPath(".kiro") .joinpath("steering", "x.md")\nwrite_text_atomic(Path(".kiro/steering/product.md"), "x")\n',
        'NAME = "dataset_record.json"\ndef f(d):\n    (d / NAME).write_text("x")\n',
        'import shutil\nshutil.copyfile("a", "NOTICE")\n',
    ],
)
def test_governed_writer_scan_flags_planted_writes(tmp_path: Path, text: str) -> None:
    assert_flags(scans.scan_governed_writers, tmp_path, f"{PKG}/x.py", text)


def test_governed_writer_scan_allows_reads_and_other_writes(tmp_path: Path) -> None:
    text = (
        'from pathlib import Path\n'
        'NAME = "dataset_record.json"\n'
        'a = Path("NOTICE").read_text()\n'
        'b = open("README.md", "r")\n'
        'c = (Path(".") / NAME).read_text()\n'
        'Path("results/report.md").write_text("x")\n'
        'open("out.txt", "w")\n'
    )
    assert_clean(scans.scan_governed_writers, tmp_path, "scripts/x.py", text)


@pytest.mark.parametrize(
    "text",
    [
        'import argparse\np = argparse.ArgumentParser()\np.add_argument("--raw-dir")\n',
        'import argparse\np = argparse.ArgumentParser()\np.add_argument("--raw_dir", type=str)\n',
        'import argparse\np = argparse.ArgumentParser()\np.add_argument("-r", "--raw")\n',
        'import os\nx = os.environ["DATA_RAW_DIR"]\n',
        'import os\nx = os.environ.get("RAW_DIR")\n',
        'import os\nx = os.getenv("STUDY_RAW")\n',
    ],
)
@pytest.mark.parametrize("rel", ["scripts/pin_study.py", "scripts/new_study_thing.py", "scripts/build_dices_split.py"])
def test_raw_dir_scan_flags_planted_options_and_environment_names(tmp_path: Path, rel: str, text: str) -> None:
    assert_flags(scans.scan_no_raw_dir_option, tmp_path, rel, text)


def test_raw_dir_scan_allows_ordinary_options_and_other_scripts(tmp_path: Path) -> None:
    ok = 'import argparse\np = argparse.ArgumentParser()\np.add_argument("--root")\np.add_argument("--dataset-id")\n'
    assert_clean(scans.scan_no_raw_dir_option, tmp_path, "scripts/pin_study.py", ok)
    assert_clean(scans.scan_no_raw_dir_option, tmp_path / "b", "scripts/download_dices.py", 'import os\nos.getenv("RAW_DIR")\n')


ORDER_OK = (
    "def _paths():\n    check_path_set([])\n"
    "def _urls():\n    https_url_problem('')\n"
    "def _anchor():\n    ensure_anchor()\n"
    "def run():\n    _paths()\n    _urls()\n    _anchor()\n"
)


def test_script_order_scan_accepts_the_design_order_even_when_helpers_are_defined_in_another_order(tmp_path: Path) -> None:
    text = (
        "def _anchor():\n    ensure_anchor()\n"  # defined first, called last
        "def _urls():\n    pin_url_problems()\n"
        "def _paths():\n    check_path_set([])\n"
        "def run():\n    _paths()\n    _urls()\n    _anchor()\n"
    )
    order = (("check_path_set",), scans.URL_CHECK_NAMES, ("ensure_anchor",))
    assert scans.scan_script_order(plant(tmp_path / "a", {"scripts/pin_study.py": text}), "scripts/pin_study.py", order) == []
    full = plant(tmp_path / "b", {"scripts/pin_study.py": ORDER_OK, "scripts/download_study.py": ORDER_OK})
    plant(full, {"scripts/load_study.py": "def run():\n    check_paths()\n    check_anchor()\n"})
    assert scans.scan_script_orders(full) == []


@pytest.mark.parametrize(
    "run_body",
    [
        "_anchor()\n    _paths()\n    _urls()",  # anchor first
        "_paths()\n    _anchor()\n    _urls()",  # anchor before the URL check
        "_urls()\n    _paths()\n    _anchor()",  # URL check before the path check
        "_paths()\n    _urls()",  # anchor never called: no function runs all checks
    ],
)
def test_script_order_scan_flags_a_wrong_or_incomplete_order(tmp_path: Path, run_body: str) -> None:
    text = (
        "def _paths():\n    check_path_set([])\n"
        "def _urls():\n    https_url_problem('')\n"
        "def _anchor():\n    ensure_anchor()\n"
        f"def run():\n    {run_body}\n"
    )
    found = scans.scan_script_order(plant(tmp_path, {"scripts/download_study.py": text}), "scripts/download_study.py", (("check_path_set",), scans.URL_CHECK_NAMES, ("ensure_anchor",)))
    assert paths_of(found) == {"scripts/download_study.py"}


def test_script_order_scan_flags_a_missing_script(tmp_path: Path) -> None:
    assert paths_of(scans.scan_script_orders(tmp_path)) == {
        "scripts/pin_study.py", "scripts/download_study.py", "scripts/load_study.py",
    }


def test_scan_all_runs_every_scan_and_reports_a_planted_violation(tmp_path: Path) -> None:
    root = plant(tmp_path, {f"{PKG}/x.py": "import openai\n", "scripts/pin_study.py": ORDER_OK, "scripts/download_study.py": ORDER_OK})
    plant(root, {"scripts/load_study.py": "def run():\n    check_paths()\n    check_anchor()\n", scans.URLTEXT_FILE: "import re\n"})
    assert paths_of(scans.scan_all(root)) == {f"{PKG}/x.py"}
