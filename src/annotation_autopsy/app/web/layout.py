"""Values every page needs: app name, skip link, the main navigation row, step list, page title.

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
SECTION_OF = {"results_pages.autopsy": "autopsy", "results_pages.engine_dev": "autopsy", "results_pages.engine_dev_published": "autopsy", "results_pages.engine_case": "autopsy",
              "results_pages.rubric": "autopsy", "results_pages.heldout": "autopsy", "results_pages.watch_section": "watch",
              "results_pages.watch": "watch", "results_pages.timeline": "watch", "results_pages.how_it_works": "watch",
              "results_pages.how_autopsy": "autopsy", "feedback_pages.outcome": "watch",
              "feedback_pages.feedback": "watch", "feedback_pages.rules": "watch",
              "live_pages.practice": "watch", "live_pages.practice_submit": "watch", "live_pages.session_start": "watch",
              "live_pages.session_stop": "watch", "live_pages.session_index": "watch", "live_pages.session_detail": "watch",
              "live_pages.delete_confirm": "watch", "live_pages.delete_confirmed": "watch"}
SECTION_LANDING = {"autopsy": "results_pages.autopsy", "watch": "results_pages.watch_section"}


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


BACK_LINK_KEY = {"autopsy": "results.nav.back.autopsy", "watch": "results.nav.back.watch"}


@dataclass(frozen=True)
class BackLink:
    """The link to the card page of the section a page sits in. The card pages and the home page have none."""
    label: str
    href: str


def back_link(results_text: Catalogue | None, endpoint: str | None) -> BackLink | None:
    section = section_of(endpoint)
    if section is None or endpoint == SECTION_LANDING[section]:
        return None
    label = _optional(results_text, BACK_LINK_KEY[section])  # proposed wording is left out, never shown
    return BackLink(label, url_for(SECTION_LANDING[section])) if label is not None else None


def navigation(results_text: Catalogue | None, endpoint: str | None) -> dict[str, object]:
    """The one main navigation row: Home, Annotation Autopsy, AI and Behaviour Watch. An item whose wording is not approved is left out."""
    section = section_of(endpoint)
    candidates = (("results.nav.home", "results_pages.home", endpoint == "results_pages.home"),
                  ("results.nav.section.autopsy", SECTION_LANDING["autopsy"], section == "autopsy"),
                  ("results.nav.section.watch", SECTION_LANDING["watch"], section == "watch"))
    items = []
    for key, target, current in candidates:
        label = _optional(results_text, key)
        if label is not None:
            items.append(NavItem(label, url_for(target), current))
    return {"main_nav": tuple(items), "section_back_link": back_link(results_text, endpoint),
            "show_steps": (endpoint or "").split(".")[0] in AUTOPSY_BLUEPRINTS or (section is None and endpoint != "results_pages.home")}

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
