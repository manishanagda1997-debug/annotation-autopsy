"""Dossier view (requirements 6 to 14). Shows a valid dossier, an error view, or a plain provider failure."""

from __future__ import annotations

from flask import Blueprint, current_app, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from annotation_autopsy.app import service
from annotation_autopsy.app.web.cards import RENAMED, pick
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("dossier_page", __name__)

HEADING_KEYS = (
    "on_this_page",
    "submission",
    "reviewer_record",
    "evidence_summary",
    "evidence_cards",
    "findings",
    "unavailable_parts",
    "details",
    "technical_details",
)


def headings() -> dict[str, str]:
    catalogue = current_app.extensions[STATE_KEY]["config"].catalogue
    return {key: catalogue.render(f"heading.{key}") for key in HEADING_KEYS}


def qc_relabel() -> tuple[str, str] | None:
    """The reviewer record shows the source QC value under the "QC decision" label once that label is approved."""
    config = current_app.extensions[STATE_KEY]["config"]
    new = pick(config.results_catalogue, (RENAMED["reviewer_decision"],))
    return (config.catalogue.render("label.reviewer_decision"), new) if new is not None else None


def render_outcome(outcome: object, case: str) -> tuple[str, int]:
    """The page for any outcome of ``open_case`` or of a refused record step."""
    catalogue = current_app.extensions[STATE_KEY]["config"].catalogue
    common = {"headings": headings(), "case": case, "qc_relabel": qc_relabel(), "labels": {"summary": catalogue.render("label.summary"), "missing_inputs": catalogue.render("label.missing_inputs")}}
    if isinstance(outcome, service.CaseView):
        recorded = catalogue.render("decision.recorded_ok") if request.args.get("recorded") == "1" else None
        return render_template("dossier.html", case_view=outcome, recorded=recorded, **common, **page(current_app, "dossier", "title.dossier")), 200
    if isinstance(outcome, service.ProviderFailure):
        return render_template("provider_error.html", message=outcome.message, back_link=catalogue.render("link.back_to_select"), **common, **page(current_app, "dossier", "title.error")), 502
    reload_label = catalogue.render("button.reload") if getattr(outcome, "error_view", "") == "E7" else None
    return render_template("error.html", error=outcome, reload_label=reload_label, **common, **page(current_app, "dossier", "title.error")), 422


@blueprint.get("/dossier/<path:case>")
def show(case: str) -> tuple[str, int] | Response:
    state = current_app.extensions[STATE_KEY]
    if state["import_result"] is None:
        return redirect(url_for("import_page.show"))
    config = state["config"]
    task_id, annotation_id = service.parse_case_key(case)
    outcome = service.open_case(config.provider, state["import_result"], task_id, annotation_id, config.decisions_dir, config.catalogue, config.guideline_lookup)
    return render_outcome(outcome, case)
