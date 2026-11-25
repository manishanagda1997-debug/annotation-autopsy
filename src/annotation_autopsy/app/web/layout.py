"""Values every page needs: app name, skip link, step list, page title. All text comes from the catalogue."""

from __future__ import annotations

from dataclasses import dataclass

from flask import Flask, url_for

from annotation_autopsy.app.messages import Catalogue

STATE_KEY = "autopsy_state"


@dataclass(frozen=True)
class Step:
    """One entry of the step list. A locked step has no link and carries a note that says when it opens."""

    label: str
    href: str | None
    current: bool
    locked_note: str | None


def steps(catalogue: Catalogue, current: str, imported: bool, selected_case: str | None) -> tuple[Step, ...]:
    """Import is always available. Select opens once files are imported, Dossier once a submission is selected."""
    targets = {
        "import": url_for("import_page.show"),
        "select": url_for("select_page.show") if imported else None,
        "dossier": url_for("dossier_page.show", case=selected_case) if imported and selected_case else None,
    }
    result: list[Step] = []
    for name in ("import", "select", "dossier"):
        is_current = name == current
        target = targets[name]
        locked = target is None and not is_current
        note = catalogue.render(f"step.{name}.locked") if locked else None
        result.append(Step(catalogue.render(f"step.{name}"), None if is_current else target, is_current, note))
    return tuple(result)


def page(app: Flask, current: str, title_key: str) -> dict[str, object]:
    """Context of the base layout for one page."""
    state = app.extensions[STATE_KEY]
    catalogue: Catalogue = state["config"].catalogue
    return {
        "app_name": catalogue.render("app.name"),
        "skip_label": catalogue.render("link.skip_to_main"),
        "page_title": catalogue.render(title_key),
        "steps": steps(catalogue, current, state["import_result"] is not None, state.get("selected_case")),
    }
