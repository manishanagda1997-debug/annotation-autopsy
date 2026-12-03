"""Task 7.1: pinned Flask, Jinja2 and Werkzeug and the app factory."""

from __future__ import annotations

import importlib.metadata
import sys
from pathlib import Path

import jinja2
import pytest
from flask import Flask

from make_lock import parse_pins
from tests.support.web_tools import html, make_app

REPO = Path(__file__).resolve().parents[2]


def pins() -> dict[str, str]:
    return parse_pins((REPO / "requirements.txt").read_text(encoding="utf-8"))


def test_flask_jinja2_werkzeug_are_pinned_with_double_equals() -> None:
    text = (REPO / "requirements.txt").read_text(encoding="utf-8")
    for line in ("Flask==3.1.3", "Jinja2==3.1.6", "Werkzeug==3.1.9"):
        assert line in text.splitlines()
    assert {k: v for k, v in pins().items() if k in {"flask", "jinja2", "werkzeug"}} == {"flask": "3.1.3", "jinja2": "3.1.6", "werkzeug": "3.1.9"}


def test_installed_versions_equal_the_pins() -> None:
    for name, version in pins().items():
        assert importlib.metadata.version(name) == version, name


def test_python_is_3_13() -> None:
    assert sys.version_info[:2] == (3, 13)


def test_create_app_returns_a_flask_app(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    assert isinstance(app, Flask)
    client = app.test_client()
    assert client.get("/").status_code == 200  # the home page (app-results Requirement 10); wording pending shows the pending state


def test_jinja_environment_uses_strict_undefined_and_autoescape(tmp_path: Path) -> None:
    env = make_app(tmp_path).jinja_env
    assert env.undefined is jinja2.StrictUndefined and env.autoescape is True
    with pytest.raises(jinja2.UndefinedError):
        env.from_string("{{ missing }}").render()
    assert env.from_string("{{ x }}").render(x="<b>") == "&lt;b&gt;"


@pytest.mark.parametrize(("method", "path", "code"), [("get", "/no-such-page", 404), ("delete", "/import", 405), ("post", "/import", 400)])
def test_error_handlers_return_plain_pages_for_400_404_405(tmp_path: Path, method: str, path: str, code: int) -> None:
    response = getattr(make_app(tmp_path).test_client(), method)(path)
    page = html(response)
    assert response.status_code == code and "This page cannot be shown" in page and "Back to Select" in page
    assert "Traceback" not in page


def test_error_handler_for_413_and_500(tmp_path: Path) -> None:
    app = make_app(tmp_path)

    @app.get("/boom")
    def boom() -> str:
        raise RuntimeError("internal detail that must not be shown")

    app.testing = False
    client = app.test_client()
    response = client.get("/boom")
    assert response.status_code == 500 and "internal detail" not in html(response)
    big = client.post("/import", data=b"x" * (app.config["MAX_CONTENT_LENGTH"] + 1), content_type="application/octet-stream")
    assert big.status_code in (400, 413) and "This page cannot be shown" in html(big)


def test_pure_modules_still_do_not_import_flask() -> None:
    from tests.app.test_purity_guard import forbidden_imports, pure_modules

    assert {str(p): forbidden_imports(p) for p in pure_modules() if forbidden_imports(p)} == {}
