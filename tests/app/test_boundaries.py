"""Task 9.5: boundaries of the app and the scope of what it reads and writes."""

from __future__ import annotations

import ast
import builtins
import io
import os
import re
import socket
from collections.abc import Iterator
from pathlib import Path

import pytest

from annotation_autopsy.app.web.config import REPO_ROOT
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.app.test_purity_guard import forbidden_imports, pure_modules
from tests.support.expected_matrix import MATRIX
from tests.support.journey_tools import journey, section, visible_text

APP = REPO_ROOT / "src" / "annotation_autopsy" / "app"
WEB = APP / "web"
MEDIA = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".svg", ".mp3", ".wav", ".flac", ".ogg", ".m4a", ".mp4", ".mov", ".avi", ".mkv", ".webm")
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def first_party_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    return {n for n in names if n.startswith("annotation_autopsy")}


def app_modules() -> list[Path]:
    return sorted(APP.rglob("*.py"))


# ---------------------------------------------------------------- import boundaries


def test_app_imports_no_engine_module() -> None:
    for path in app_modules():
        for name in first_party_imports(path):
            # Stage 11: the results loaders may read the Stage 6 data contracts (formats and the rule-record loader).
            contracts = ("annotation_autopsy.watch.formats", "annotation_autopsy.watch.review") if "results" in path.parts else ()
            # Stage 13: the live recorder reuses the Stage 6 watch formats, identity and observation helpers (no engine).
            live_ok = ("live" in path.parts or path.name == "routes_live.py") and name.startswith("annotation_autopsy.watch.")
            assert name.startswith(("annotation_autopsy.app", "annotation_autopsy.report")) or name in contracts or live_ok, (path.name, name)


def test_app_imports_nothing_from_the_research_package() -> None:
    for path in app_modules():
        assert not {n for n in first_party_imports(path) if ".research" in n or ".ingest" in n or ".reference" in n}, path.name


def test_pure_modules_do_not_import_flask_jinja2_or_werkzeug() -> None:
    assert {str(p): forbidden_imports(p) for p in pure_modules() if forbidden_imports(p)} == {}


ROUTE_ALLOWED = {
    "annotation_autopsy.app",
    "annotation_autopsy.app.service",
    "annotation_autopsy.app.vm_decision",
    "annotation_autopsy.app.web.layout",
    "annotation_autopsy.app.web.routes_dossier",
}
WIRING_ALLOWED = {  # the app factory, configuration and layout wire the parts together
    "annotation_autopsy.app.display",  # display-only time and duration formatting (template filters)
    "annotation_autopsy.app.import_result",
    "annotation_autopsy.app.live.config",  # Stage 13: the live recorder configuration
    "annotation_autopsy.app.messages",
    "annotation_autopsy.app.provider",
    "annotation_autopsy.app.sample_importer",
    "annotation_autopsy.app.service",
}


def test_web_package_imports_only_service_viewmodel_and_config_modules() -> None:
    for path in sorted(WEB.glob("*.py")):
        names = first_party_imports(path)
        assert not {n for n in names if n.startswith("annotation_autopsy.report")}, path.name
        assert "annotation_autopsy.app.decision_file" not in names, path.name
        # Stage 11: the read-only results loaders are a service layer for the results pages and their configuration.
        # Stage 13: the live routes call the live recorder modules (receiver, session, store, practice, translate, config).
        prefixes = ("annotation_autopsy.app.web", "annotation_autopsy.app.results.") + (("annotation_autopsy.app.live.", "annotation_autopsy.watch.formats") if path.name == "routes_live.py" else ())
        own = {n for n in names if not n.startswith(prefixes)}
        allowed = ROUTE_ALLOWED if path.name.startswith("routes_") else ROUTE_ALLOWED | WIRING_ALLOWED
        assert own <= allowed, (path.name, own - allowed)


# ---------------------------------------------------------------- what the app reads and writes during a run


class Recorder:
    def __init__(self) -> None:
        self.reads: list[str] = []
        self.writes: list[str] = []
        self.connections: list[object] = []
        self.pages: dict[str, str] = {}
        self.decisions: Path = Path()


def run_everything(decisions: Path) -> dict[str, str]:
    pages: dict[str, str] = {}
    for sample_id in sorted(MATRIX):
        pages[sample_id] = journey(decisions, sample_id).pages["dossier"]
    walk = journey(decisions, "S01")
    form_page = walk.client.get(f"/dossier/{walk.case}/decision").get_data(as_text=True)
    sha = re.search(r'name="dossier_sha256" value="([0-9a-f]{64})"', form_page).group(1)
    form = {TOKEN_FIELD: walk.token, "dossier_sha256": sha, "decision": "uphold_reviewer_decision", "role": "qa_lead", "rationale": ""}
    walk.client.post(f"/dossier/{walk.case}/decision/record", data=form)
    return pages


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Recorder]:
    """One run over every sample plus one recorded decision, with every file open and connection recorded."""
    rec = Recorder()
    real_open, real_os_open = io.open, os.open

    def recording_open(file: object, mode: str = "r", *args: object, **kwargs: object) -> object:
        target = rec.writes if any(c in mode for c in "wax+") else rec.reads
        target.append(os.fspath(file) if isinstance(file, (str, os.PathLike)) else str(file))
        return real_open(file, mode, *args, **kwargs)

    def recording_os_open(path: object, flags: int, *args: object, **kwargs: object) -> int:
        (rec.writes if flags & WRITE_FLAGS else rec.reads).append(os.fspath(path))
        return real_os_open(path, flags, *args, **kwargs)

    def recording_connect(*args: object, **kwargs: object) -> None:
        rec.connections.append(args)
        raise OSError("blocked")

    rec.decisions = tmp_path_factory.mktemp("boundaries") / "decisions"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(builtins, "open", recording_open)
        patch.setattr(io, "open", recording_open)
        patch.setattr(os, "open", recording_os_open)
        patch.setattr(socket, "create_connection", recording_connect)
        patch.setattr(socket.socket, "connect", recording_connect)
        rec.pages = run_everything(rec.decisions)
    yield rec


def test_app_writes_only_decision_files(recorded: Recorder) -> None:
    assert recorded.writes, "the recorded decision must show up as a write"
    for path in recorded.writes:
        resolved = Path(path).resolve()
        assert resolved.parent == recorded.decisions.resolve() and resolved.name.endswith(".decision.json"), path


def test_app_never_reads_the_demographics_files(recorded: Recorder) -> None:
    for path in recorded.reads:
        posix = Path(path).as_posix().lower()
        assert "demographic" not in posix and "/data/raw/" not in posix and "/research/" not in posix, path
        assert "/data/processed/" not in posix, path  # the run uses a temporary decisions folder


def test_app_does_not_open_image_audio_or_video_files(recorded: Recorder) -> None:
    assert not [p for p in (*recorded.reads, *recorded.writes) if p.lower().endswith(MEDIA)]


def test_app_makes_no_outbound_connection(recorded: Recorder) -> None:
    assert recorded.connections == []

def test_no_dossier_is_read_on_import_and_select(tmp_path: Path) -> None:
    from tests.support.web_tools import html, imported, make_app

    app = make_app(tmp_path)
    provider = app.extensions["autopsy_state"]["config"].provider
    calls: list[object] = []
    original = provider.get_dossier
    provider.get_dossier = lambda *a: calls.append(a) or original(*a)  # type: ignore[method-assign]
    client = app.test_client()
    value = imported(client)
    html(client.get("/import"))
    html(client.get("/select"))
    client.post("/select", data={TOKEN_FIELD: value, "case": "DEMO-T-001/DEMO-A-001"})
    assert calls == []
    client.get("/dossier/DEMO-T-001/DEMO-A-001")
    assert len(calls) == 1  # only the dossier step asks the provider


def test_no_identifier_becomes_a_person_level_score_history_or_ranking(recorded: Recorder) -> None:
    for sample_id, page in recorded.pages.items():
        text = visible_text(page).lower()
        assert not re.search(r"\b(score|scores|rank|ranking|ranked|leaderboard|track record|per worker|per reviewer)\b", text), sample_id
        assert "worker-demo-01" not in page, sample_id  # the worker reference is not shown at all
        outside = page.replace(section(page, '<section id="reviewer-record"'), "")
        assert "reviewer-demo-01" not in outside, sample_id  # the reviewer appears only in the reviewer record


def test_results_import_no_engine_evaluation_gold_provider_or_detector() -> None:
    """app-results 1.3: the results loaders read other stages' outputs as files and import only the Stage 6 contracts."""
    banned = ("annotation_autopsy.engine", "annotation_autopsy.evaluation", "annotation_autopsy.benchmark",
              "annotation_autopsy.model_answers", "annotation_autopsy.watch.patterns", "annotation_autopsy.watch.coverage",
              "annotation_autopsy.watch.model_match", "annotation_autopsy.watch.observations", "annotation_autopsy.watch.report",
              "annotation_autopsy.watch.input")
    contracts = {"annotation_autopsy.watch.formats", "annotation_autopsy.watch.review"}
    results_modules = sorted((APP / "results").glob("*.py")) + sorted(WEB.glob("routes_*.py"))
    assert results_modules
    for path in results_modules:
        names = first_party_imports(path)
        assert not {n for n in names if n.startswith(banned)}, path.name
        assert {n for n in names if n.startswith("annotation_autopsy.watch")} <= contracts, path.name
    for contract in contracts:  # the two contracts pull in nothing but each other
        module = REPO_ROOT / "src" / Path(*contract.split(".")).with_suffix(".py")
        assert first_party_imports(module) <= contracts, contract
