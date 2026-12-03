"""Values every page needs: app name, skip link, home link, section navigation, step list, page title.

All text comes from the catalogues. The home link and the section navigation (app-results Requirements 1.1 and 10) use
results-catalogue entries; while those are not approved they are left out, never shown as proposed wording.
"""

from __future__ import annotations

from dataclasses import dataclass

from flask import Flask, has_request_context, request, url_for

from annotation_autopsy.app.messages import BlockedMessageError, Catalogue

STATE_KEY = "autopsy_state"

# Section of every page, by endpoint. The step list (Import, Select, Dossier) belongs to Annotation Autopsy.
AUTOPSY_BLUEPRINTS = ("import_page", "select_page", "dossier_page", "decision_page")
SECTION_OF = {"results_pages.autopsy": "autopsy", "results_pages.engine_dev": "autopsy", "results_pages.engine_case": "autopsy",
              "results_pages.rubric": "autopsy", "results_pages.heldout": "autopsy", "results_pages.watch_section": "watch",
              "results_pages.watch": "watch", "results_pages.timeline": "watch", "feedback_pages.outcome": "watch",
              "feedback_pages.feedback": "watch", "feedback_pages.rules": "watch"}
SECTION_LANDING = {"autopsy": "results_pages.autopsy", "watch": "results_pages.watch_section"}
SECTION_NAV = {
    "autopsy": (("engine_dev", "results_pages.engine_dev"), ("rubric", "results_pages.rubric"), ("heldout", "results_pages.heldout")),
    "watch": (("watch_report", "results_pages.watch"), ("timeline", "results_pages.timeline"), ("feedback", "feedback_pages.feedback"),
              ("rule_review", "feedback_pages.rules")),
}
CURRENT_AS = {"results_pages.engine_case": "results_pages.engine_dev", "feedback_pages.outcome": "results_pages.watch"}


@dataclass(frozen=True)
class NavItem:
    """One link of a section navigation. The current page is marked and not a link."""

    label: str
    href: str
    current: bool


def section_of(endpoint: str | None) -> str | None:
    if endpoint is None:
        return None
    if endpoint.split(".")[0] in AUTOPSY_BLUEPRINTS:
        return "autopsy"
    return SECTION_OF.get(endpoint)


def _optional(catalogue: Catalogue | None, key: str) -> str | None:
    if catalogue is None:
        return None
    try:
        return catalogue.render(key)
    except BlockedMessageError:
        return None


def navigation(results_text: Catalogue | None, endpoint: str | None) -> dict[str, object]:
    """Home link and section navigation, or nothing for a part whose wording is not approved."""
    section = section_of(endpoint)
    current = CURRENT_AS.get(endpoint or "", endpoint)
    home = _optional(results_text, "results.nav.home")
    context: dict[str, object] = {"home_label": home, "home_href": url_for("results_pages.home") if home else None,
                                  "is_home": endpoint == "results_pages.home", "section_label": None, "section_href": None,
                                  "section_nav": (), "show_steps": section != "watch" and endpoint != "results_pages.home"}
    if section is None:
        return context
    label = _optional(results_text, f"results.nav.section.{section}")
    items = [(_optional(results_text, f"results.nav.{name}"), target) for name, target in SECTION_NAV[section]]
    if label is None or any(text is None for text, _ in items):
        return context
    context.update(section_label=label, section_href=url_for(SECTION_LANDING[section]),
                   section_nav=tuple(NavItem(text, url_for(target), target == current) for text, target in items))
    return context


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
    } | navigation(getattr(state["config"], "results_catalogue", None), request.endpoint if has_request_context() else None)
