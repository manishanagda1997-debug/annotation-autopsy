"""Helpers for the full journey tests: walk Import, Select and Dossier with the Flask test client."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

from flask import Flask
from flask.testing import FlaskClient

from annotation_autopsy.app.web.config import REPO_ROOT
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from tests.support.web_tools import html, imported, make_app

BUNDLE = REPO_ROOT / "data" / "demo_samples"
OPENED_DIRECTLY = {"S09": "no-sidecar", "S25": "demo"}  # no review record, so Select does not list them


def sample_case(sample_id: str) -> str:
    case = json.loads((BUNDLE / "dossiers" / f"{sample_id}.dossier.json").read_text(encoding="utf-8"))["case"]
    return case["task_id"] if case["annotation_id"] is None else f"{case['task_id']}/{case['annotation_id']}"


def listed_cases(select_page: str) -> list[str]:
    return re.findall(r'name="case" value="([^"]+)"', select_page)


class Journey:
    """One walk through the app for one sample. Pages are kept for later checks."""

    def __init__(self, app: Flask, client: FlaskClient, sample_id: str) -> None:
        self.app, self.client, self.sample_id = app, client, sample_id
        self.case = sample_case(sample_id)
        self.pages: dict[str, str] = {}
        self.token = ""

    def run(self) -> Journey:
        self.token = imported(self.client)
        self.pages["import"] = html(self.client.get("/import"))
        self.pages["select"] = html(self.client.get("/select"))
        if self.sample_id in OPENED_DIRECTLY:
            assert self.case not in listed_cases(self.pages["select"])
        else:
            assert self.case in listed_cases(self.pages["select"]), self.case
            chosen = self.client.post("/select", data={TOKEN_FIELD: self.token, "case": self.case})
            assert chosen.status_code == 302 and chosen.headers["Location"].endswith(f"/dossier/{self.case}")
        response = self.client.get(f"/dossier/{self.case}")
        assert response.status_code == 200, html(response)[:400]
        self.pages["dossier"] = html(response)
        return self


def journey(decisions_dir: Path, sample_id: str) -> Journey:
    app = make_app(decisions_dir, OPENED_DIRECTLY.get(sample_id, "demo"))
    return Journey(app, app.test_client(), sample_id).run()


class _Text(HTMLParser):
    """Visible text nodes of a page: no script, no style, no attribute values."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "title"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "title"}:
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.nodes.append(data.strip())


def text_nodes(page: str) -> list[str]:
    parser = _Text()
    parser.feed(page)
    return parser.nodes


def visible_text(page: str) -> str:
    return " ".join(text_nodes(page))


def section(page: str, opening: str) -> str:
    """The HTML of one ``<section ...>`` from its opening tag text to its matching end."""
    start = page.index(opening)
    depth, i = 0, start
    for match in re.finditer(r"<(/?)section\b", page[start:]):
        depth += -1 if match.group(1) else 1
        if depth == 0:
            i = start + match.end()
            break
    return page[start : page.index(">", i) + 1]
