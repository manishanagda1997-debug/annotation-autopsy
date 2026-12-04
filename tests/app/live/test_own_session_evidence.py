"""Own-session activation (live-activity-recorder, task 17.2; Requirements 19.1, 19.3, 19.5, 19.6, 19.7, 19.9).

Made-up data only. Every evidence file is written under the test's temporary folder, outside the repository, apart
from the committed example, which must be refused.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.config import ENV_OWN_SESSION_EVIDENCE, LiveConfig, live_config_from_env
from annotation_autopsy.app.live.evidence import build_activation_source, read_own_session_evidence
from annotation_autopsy.app.live.session import SessionError, SessionManager
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.routes_live import RUNTIME_KEY
from tests.app.live.test_practice_wiring import APPROVED, ORIGIN, token_of
from tests.app.live.translate_helpers import SALT

EXAMPLE = REPO_ROOT / "docs" / "live_recorder_own_session_evidence.example.json"
MODES = ("focus_mode", "ai_tool_mode")
OFF = {"focus_mode": False, "ai_tool_mode": False}


def valid_document(modes: tuple[str, ...] = MODES) -> dict:
    """The committed example with its two example fields removed, limited to ``modes``."""
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    del data["example_only"], data["example_note"]
    data["modes"] = {mode: data["modes"][mode] for mode in modes}
    return data


def write(folder: Path, data: object, name: str = "own_session_evidence.json") -> Path:
    path = folder / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, evidence_path: Path | None):  # noqa: ANN201
    monkeypatch.setenv("WATCH_REPORT_SALT", SALT)
    store = tmp_path / "live_store"
    store.mkdir()
    live = LiveConfig(extension_origin=ORIGIN, store_path=store, repo_root=REPO_ROOT, own_session_evidence=evidence_path)
    config = replace(demo_config(REPO_ROOT, decisions_dir=tmp_path / "decisions"), live_catalogue=APPROVED, live=live)
    app = create_app(config)
    return app, app.test_client(), store


def start(client, app, **modes: str):  # noqa: ANN001, ANN201
    token = token_of(client.get("/live/practice").get_data(as_text=True))
    html = client.post("/live/session/start", data={"form_token": token, "own_session": "yes", **modes}).get_data(as_text=True)
    runtime = app.extensions[RUNTIME_KEY]
    return html, runtime.sessions.modes_on(runtime.current_session)


# ---------------------------------------------------------------- the reader
def test_valid_file_gives_each_mode_its_own_activation_and_notice(tmp_path: Path) -> None:
    pairs = read_own_session_evidence(write(tmp_path, valid_document()), REPO_ROOT)
    assert set(pairs) == set(MODES)
    assert {pairs[m][0].mode for m in MODES} == set(MODES)
    assert pairs["focus_mode"][0].notice_version != pairs["ai_tool_mode"][0].notice_version
    assert pairs["focus_mode"][1].release_evidence_ref != pairs["ai_tool_mode"][1].release_evidence_ref


def test_example_file_is_never_loaded_as_evidence() -> None:
    assert json.loads(EXAMPLE.read_text(encoding="utf-8"))["example_only"] is True
    assert read_own_session_evidence(EXAMPLE, REPO_ROOT) == {}
    assert build_activation_source(EXAMPLE, REPO_ROOT)("focus_mode") is None


def test_example_copied_outside_with_its_marker_is_still_refused(tmp_path: Path) -> None:
    path = write(tmp_path, json.loads(EXAMPLE.read_text(encoding="utf-8")))
    assert read_own_session_evidence(path, REPO_ROOT) == {}


def test_file_inside_the_repository_is_refused() -> None:
    # The example lives inside the repository; a path given through a relative part is resolved first.
    assert read_own_session_evidence(REPO_ROOT / "docs" / ".." / "docs" / EXAMPLE.name, REPO_ROOT) == {}


def test_a_valid_document_inside_the_repository_is_refused(tmp_path: Path) -> None:
    path = write(tmp_path, valid_document())
    assert read_own_session_evidence(path, repo_root=tmp_path) == {}  # the folder is treated as the repository


def test_not_set_and_missing_file_give_nothing(tmp_path: Path) -> None:
    assert read_own_session_evidence(None, REPO_ROOT) == {}
    assert read_own_session_evidence(tmp_path / "absent.json", REPO_ROOT) == {}
    assert read_own_session_evidence(tmp_path, REPO_ROOT) == {}  # a folder, not a file


def _broken(kind: str) -> object:
    data = valid_document()
    if kind == "bad_json":
        return "{not json"
    if kind == "real_worker_scope":
        data["scope"] = "real_worker"
    elif kind == "no_scope":
        del data["scope"]
    elif kind == "empty_label":
        data["session_label"] = " "
    elif kind == "no_label":
        del data["session_label"]
    elif kind == "unknown_field":
        data["extra"] = "x"
    elif kind == "not_object":
        return "[]"
    return data


@pytest.mark.parametrize("kind", ["bad_json", "real_worker_scope", "no_scope", "empty_label", "no_label",
                                  "unknown_field", "not_object"])
def test_invalid_file_gives_nothing(tmp_path: Path, kind: str) -> None:
    assert read_own_session_evidence(write(tmp_path, _broken(kind)), REPO_ROOT) == {}


def test_mode_entry_under_the_wrong_key_or_failing_the_stage6_check_is_dropped(tmp_path: Path) -> None:
    data = valid_document()
    data["modes"]["ai_tool_mode"] = data["modes"]["focus_mode"]  # a focus entry filed under the AI-tool key
    pairs = read_own_session_evidence(write(tmp_path, data, "swapped.json"), REPO_ROOT)
    assert set(pairs) == {"focus_mode"}
    data = valid_document()
    data["modes"]["focus_mode"]["release_evidence"]["lawful_basis_ref"] = None  # a required field missing
    pairs = read_own_session_evidence(write(tmp_path, data, "gap.json"), REPO_ROOT)
    assert set(pairs) == {"ai_tool_mode"}


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.sampled_from([(), ("focus_mode",), ("ai_tool_mode",), MODES]))
def test_only_the_modes_in_the_file_are_supplied(tmp_path: Path, modes: tuple[str, ...]) -> None:
    """**Validates: Requirements 19.5, 19.6**"""
    pairs = read_own_session_evidence(write(tmp_path, valid_document(modes)), REPO_ROOT)
    assert set(pairs) == set(modes)


# ---------------------------------------------------------------- configuration
def test_config_reads_the_path_from_the_environment(tmp_path: Path) -> None:
    env = {"AA_LIVE_STORE": str(tmp_path / "s"), "AA_LIVE_EXTENSION_ORIGIN": ORIGIN}
    assert live_config_from_env(REPO_ROOT, env).own_session_evidence is None  # type: ignore[union-attr]
    env[ENV_OWN_SESSION_EVIDENCE] = str(tmp_path / "e.json")
    assert live_config_from_env(REPO_ROOT, env).own_session_evidence == tmp_path / "e.json"  # type: ignore[union-attr]


# ---------------------------------------------------------------- real workers
def test_never_accepted_for_a_session_that_is_not_an_own_session(tmp_path: Path) -> None:
    pair = build_activation_source(write(tmp_path, valid_document()), REPO_ROOT)("focus_mode")
    assert pair is not None
    manager = SessionManager()
    with pytest.raises(SessionError):
        manager.start("a" * 64, False)
    with pytest.raises(SessionError):  # no session of any other kind exists to switch a mode on for
        manager.enable_mode("a" * 64, pair[0], pair[1])


# ---------------------------------------------------------------- the app
def test_valid_file_switches_on_each_mode_separately(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch, write(tmp_path, valid_document()))
    _, modes = start(client, app, focus_mode="yes")
    assert modes == {"focus_mode": True, "ai_tool_mode": False}
    client.post("/live/session/stop", data={"form_token": token_of(client.get("/live/practice").get_data(as_text=True))})
    _, modes = start(client, app, ai_tool_mode="yes")
    assert modes == {"focus_mode": False, "ai_tool_mode": True}


def test_valid_file_switches_on_both_when_both_are_chosen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, store = make_app(tmp_path, monkeypatch, write(tmp_path, valid_document()))
    _, modes = start(client, app, focus_mode="yes", ai_tool_mode="yes")
    assert modes == {"focus_mode": True, "ai_tool_mode": True}
    stored = "".join(p.read_text(encoding="utf-8") for p in store.rglob("*.json"))
    assert "release_evidence" not in stored and "example-focus-notice-1" not in stored  # no copy in the Live_Store


def test_one_mode_in_the_file_leaves_the_other_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app, client, _ = make_app(tmp_path, monkeypatch, write(tmp_path, valid_document(("ai_tool_mode",))))
    html, modes = start(client, app, focus_mode="yes", ai_tool_mode="yes")
    assert modes == {"focus_mode": False, "ai_tool_mode": True}
    assert "Focus mode stays off" in html


@pytest.mark.parametrize("which", ["not_set", "missing", "invalid", "example"])
def test_without_a_valid_file_both_modes_stay_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, which: str) -> None:
    path = {"not_set": None, "missing": tmp_path / "absent.json", "example": EXAMPLE,
            "invalid": write(tmp_path, _broken("real_worker_scope"))}[which]
    app, client, store = make_app(tmp_path, monkeypatch, path)
    html, modes = start(client, app, focus_mode="yes", ai_tool_mode="yes")
    assert modes == OFF
    assert "Focus mode stays off" in html
    assert json.loads(next((store / "sessions").glob("*.json")).read_text(encoding="utf-8"))["modes_on"] == []
    assert (app.extensions[RUNTIME_KEY].activation_source is None) == (which == "not_set")
