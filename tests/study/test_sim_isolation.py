"""Simulator isolation and wording (study task 24.9; R13.10, R13.11, R13.14)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from annotation_autopsy.simulation.generate import generate_group, write_group
from tests.support.study_sim import plan

ROOT = Path(__file__).resolve().parents[2]
SOURCES = sorted((ROOT / "src" / "annotation_autopsy" / "simulation").glob("*.py")) + [ROOT / "scripts" / "simulate_workers.py"]
# patterns.freeze is the one exception (decision P10): the evaluation gate hashes frozen files and reads no value.
ALLOWED_IMPORTS = ("annotation_autopsy.simulation", "annotation_autopsy.activity", "annotation_autopsy.patterns.freeze")
FORBIDDEN_WORDS = re.compile(r"\b(bots?|cheaters?|cheating|spammers?|caught|ai users?|malicious)\b", re.IGNORECASE)
FORBIDDEN_PATHS = ("data/raw", "data/processed", '"raw"', "'raw'", '"processed"', "'processed'")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_no_simulator_module_imports_a_real_loader_or_a_model_client(path: Path) -> None:
    first_party = [n for n in _imports(path) if n.startswith("annotation_autopsy")]
    assert all(n.startswith(ALLOWED_IMPORTS) for n in first_party), first_party
    assert not {"urllib.request", "http.client", "socket", "requests", "httpx"} & set(_imports(path))


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_no_simulator_module_names_a_real_data_folder(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not [p for p in FORBIDDEN_PATHS if p in text]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_simulator_wording(path: Path) -> None:
    assert not FORBIDDEN_WORDS.findall(path.read_text(encoding="utf-8"))


def test_outputs_call_no_worker_a_bot_or_an_ai_user(tmp_path: Path) -> None:
    folder = write_group(plan(), generate_group(plan(), "development", per_block=1), tmp_path)
    for path in folder.iterdir():
        assert not FORBIDDEN_WORDS.findall(path.read_text(encoding="utf-8")), path.name


def test_the_wording_check_is_not_vacuous() -> None:
    assert FORBIDDEN_WORDS.findall("this " + "bo" + "t was cau" + "ght")
