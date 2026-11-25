"""Helpers for the web tests: an app on the committed bundle with a temporary decisions folder."""

from __future__ import annotations

import re
from pathlib import Path

from flask import Flask
from flask.testing import FlaskClient

from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.forms import TOKEN_FIELD

TOKEN = re.compile(r'name="' + TOKEN_FIELD + r'" value="([^"]+)"')


def make_app(decisions_dir: Path, import_name: str = "demo") -> Flask:
    app = create_app(demo_config(REPO_ROOT, decisions_dir=decisions_dir, import_name=import_name))
    app.testing = True
    return app


def token(client: FlaskClient) -> str:
    match = TOKEN.search(client.get("/import").get_data(as_text=True))
    assert match is not None
    return match.group(1)


def imported(client: FlaskClient) -> str:
    """Run the import step and return the form token."""
    value = token(client)
    response = client.post("/import", data={TOKEN_FIELD: value})
    assert response.status_code == 302
    return value


def esc(text: str) -> str:
    """``text`` escaped the way Jinja2 autoescaping writes it."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&#34;").replace("'", "&#39;")


def esc(text: str) -> str:
    """``text`` escaped the way Jinja2 autoescaping writes it."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&#34;").replace("'", "&#39;")


def html(response: object) -> str:
    return response.get_data(as_text=True)  # type: ignore[attr-defined]
