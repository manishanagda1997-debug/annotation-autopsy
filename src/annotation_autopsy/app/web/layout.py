"""Values every page needs: app name, skip link, step list, page title. All text comes from the catalogue."""

from __future__ import annotations

from dataclasses import dataclass

from flask import Flask, url_for

from annotation_autopsy.app.messages import Catalogue

STATE_KEY = "autopsy_state"


@dataclass(frozen=True)
class Step:
    label: str
    href: str | None
    current: bool


def steps(catalogue: Catalogue, current: str, imported: bool) -> tuple[Step, ...]:
    """Import is always reachable, Select once data is imported. Dossier is reached from Select only."""
    reachable = {"import": True, "select": imported, "dossier": False}
    endpoints = {"import": "import_page.show", "select": "select_page.show", "dossier": None}
    result: list[Step] = []
    for name in ("import", "select", "dossier"):
        endpoint = endpoints[name]
        href = url_for(endpoint) if endpoint and reachable[name] and name != current else None
        result.append(Step(catalogue.render(f"step.{name}"), href, name == current))
    return tuple(result)


def page(app: Flask, current: str, title_key: str) -> dict[str, object]:
    """Context of the base layout for one page."""
    state = app.extensions[STATE_KEY]
    catalogue: Catalogue = state["config"].catalogue
    return {
        "app_name": catalogue.render("app.name"),
        "skip_label": catalogue.render("link.skip_to_main"),
        "page_title": catalogue.render(title_key),
        "steps": steps(catalogue, current, state["import_result"] is not None),
    }
