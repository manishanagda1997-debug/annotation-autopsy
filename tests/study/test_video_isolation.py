"""Video_Test isolation tests (study task 26.5; R19.1, R19.2, R19.8, R19.11, R19.12)."""
from __future__ import annotations

import ast
import inspect
import re
import subprocess
import sys
from pathlib import Path

import pytest

from annotation_autopsy.simulation import video
from annotation_autopsy.simulation.video import (
    VideoRecordError,
    playback_times,
    read_video_records,
)
from tests.support.study_video import PLAN_FILE, ROOT

SRC = ROOT / "src" / "annotation_autopsy"
VIDEO_MODULE = SRC / "simulation" / "video.py"
SCRIPT = ROOT / "scripts" / "simulate_video_test.py"
OWN_FILES = [VIDEO_MODULE, SCRIPT, PLAN_FILE]

STANDARD_AND_ALLOWED = {
    "__future__", "csv", "hashlib", "io", "json", "math", "random", "collections", "dataclasses", "fractions",
    "pathlib", "typing", "pydantic", "annotation_autopsy", "argparse", "sys",
}
FORBIDDEN_IMPORTS = {
    "cv2", "PIL", "moviepy", "imageio", "ffmpeg", "av", "skimage", "matplotlib", "numpy", "pandas", "torch",
    "openai", "anthropic", "google", "groq", "ollama", "requests", "httpx", "urllib", "http", "socket",
    "subprocess", "aiohttp",
}
FORBIDDEN_WORDS = re.compile(r"\b(bots?|cheaters?|cheating|spammers?|caught|ai users?|malicious)\b", re.IGNORECASE)


def _import_names(source: str) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            names.append(base)
            names += [f"{base}.{a.name}" for a in node.names]
    return names


def imports_video(source: str) -> bool:
    """True when the source imports ``simulation.video`` in any absolute or relative form."""
    for name in _import_names(source):
        parts = name.lstrip(".").split(".")
        if name.endswith("simulation.video") or ".simulation.video." in name + "." or parts[-2:] == ["simulation", "video"]:
            return True
        if name.startswith(".") and name.lstrip(".") in ("video", "simulation.video"):
            return True
    return False


# ---------------------------------------------------------------- submission times give no playback time
def test_a_fixture_with_only_submission_times_yields_no_playback_time(tmp_path: Path) -> None:
    rows = [{"submission_time": str(1767225600000 + n * 60000)} for n in range(10)]
    assert playback_times(rows) == [None] * 10
    assert all(p is None for p in playback_times([{"submission_time": "1", "playback_time_ms": ""}]))
    path = tmp_path / "records.csv"
    path.write_text("worker_id,submission_time\nSIM-VT-D001,1\nSIM-VT-D001,61000\n", encoding="utf-8")
    with pytest.raises(VideoRecordError):
        read_video_records(path)


def test_no_function_takes_a_submission_time_into_a_playback_function() -> None:
    for name in ("automation_playback", "control_playback", "_playback", "video_lengths"):
        function = getattr(video, name)
        assert not [p for p in inspect.signature(function).parameters if "submission" in p], name
        source = inspect.getsource(function)
        assert "submission" not in source.lower(), name
    assert not [p for p in inspect.signature(video.submission_time).parameters if "playback" in p or "length" in p]
    assert "playback" not in inspect.getsource(video.submission_time).lower()


def test_no_module_function_subtracts_or_converts_submission_times() -> None:
    tree = ast.parse(VIDEO_MODULE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Sub):
            text = ast.unparse(node)
            assert "submission" not in text, text
    assert not re.search(r"playback\w*\s*=\s*[^\n]*submission", VIDEO_MODULE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the module imports nothing it must not
@pytest.mark.parametrize("path", [VIDEO_MODULE, SCRIPT], ids=lambda p: p.name)
def test_no_video_image_ai_or_network_import(path: Path) -> None:
    roots = {n.lstrip(".").split(".")[0] for n in _import_names(path.read_text(encoding="utf-8"))}
    assert not roots & FORBIDDEN_IMPORTS
    assert roots <= STANDARD_AND_ALLOWED, roots - STANDARD_AND_ALLOWED
    first_party = [n for n in _import_names(path.read_text(encoding="utf-8")) if n.startswith("annotation_autopsy")]
    assert all(n.startswith("annotation_autopsy.simulation") for n in first_party), first_party


@pytest.mark.parametrize("path", [VIDEO_MODULE, SCRIPT], ids=lambda p: p.name)
def test_no_real_data_folder_and_no_video_file_name(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert not [p for p in ("data/raw", "data/processed", '"raw"', "'raw'", '"processed"', "'processed'") if p in text]
    assert not re.search(r"\.(mp4|mov|avi|mkv|webm|png|jpe?g|gif|wav|mp3)\b", text, re.IGNORECASE)


@pytest.mark.parametrize("path", OWN_FILES, ids=lambda p: p.name)
def test_wording(path: Path) -> None:
    assert not FORBIDDEN_WORDS.findall(path.read_text(encoding="utf-8"))


def test_the_outputs_use_only_the_approved_terms(tmp_path: Path) -> None:
    plan, _ = video.read_plan(PLAN_FILE)
    for group in video.GROUPS:
        folder = video.write_group(plan, video.generate_group(plan, group), tmp_path)
        for path in folder.iterdir():
            assert not FORBIDDEN_WORDS.findall(path.read_text(encoding="utf-8")), path.name


def test_the_wording_check_is_not_vacuous() -> None:
    assert FORBIDDEN_WORDS.findall("this " + "bo" + "t was cau" + "ght")


# ---------------------------------------------------------------- no core module imports simulation.video
def _core_sources() -> list[Path]:
    simulation = SRC / "simulation"
    return [p for p in sorted(SRC.rglob("*.py")) if simulation not in p.parents]


def test_no_core_module_imports_simulation_video() -> None:
    sources = _core_sources()
    assert len(sources) > 50
    offenders = [p.relative_to(ROOT).as_posix() for p in sources if imports_video(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_no_other_simulation_module_imports_simulation_video() -> None:
    others = [p for p in sorted((SRC / "simulation").glob("*.py")) if p.name != "video.py"]
    assert others and not [p.name for p in others if imports_video(p.read_text(encoding="utf-8"))]


@pytest.mark.parametrize(
    "source",
    [
        "import annotation_autopsy.simulation.video",
        "import annotation_autopsy.simulation.video as v",
        "from annotation_autopsy.simulation.video import generate_group",
        "from annotation_autopsy.simulation import video",
        "from .simulation import video",
        "from .simulation.video import satisfies",
        "from . import video",
        "from .video import satisfies",
    ],
)
def test_the_import_scan_finds_every_import_form(source: str) -> None:
    assert imports_video(source)


@pytest.mark.parametrize("source", ["import annotation_autopsy.simulation.rng", "from annotation_autopsy.simulation import generate", "import video_tools"])
def test_the_import_scan_does_not_flag_other_modules(source: str) -> None:
    assert not imports_video(source)


def test_the_core_work_does_not_depend_on_the_video_test() -> None:
    """The study core modules import and run with simulation.video made unavailable."""
    code = (
        "import sys, importlib, pkgutil\n"
        "sys.modules['annotation_autopsy.simulation.video'] = None\n"
        "import annotation_autopsy.ingest.study as package\n"
        "names = [m.name for m in pkgutil.iter_modules(package.__path__, 'annotation_autopsy.ingest.study.')]\n"
        "for name in names:\n"
        "    importlib.import_module(name)\n"
        "print(len(names))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env=_env())
    assert result.returncode == 0, result.stderr
    assert int(result.stdout.strip()) > 10


def _env() -> dict[str, str]:
    import os

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return env
