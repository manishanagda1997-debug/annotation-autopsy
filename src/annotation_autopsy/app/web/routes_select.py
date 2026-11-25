"""Select screen (requirement 3). Lists only rejected and disputed submissions; reads no dossier."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from annotation_autopsy.app import service
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("select_page", __name__)

COLUMNS = ("task_id", "annotation_id", "reviewer_decision", "decision_class", "reviewed_at", "qc_evidence")


@blueprint.get("/select")
def show() -> str | Response:
    state = current_app.extensions[STATE_KEY]
    result = state["import_result"]
    if result is None:
        return redirect(url_for("import_page.show"))
    catalogue = state["config"].catalogue
    return render_template(
        "select.html",
        view=service.select_view(result, catalogue),
        columns=[catalogue.render(f"label.{c}") for c in COLUMNS],
        select_label=catalogue.render("button.select_submission"),
        loading=catalogue.render("status.loading"),
        back_link=catalogue.render("link.back_to_import"),
        ambiguous_label=catalogue.render("label.ambiguous"),
        **page(current_app, "select", "title.select"),
    )


@blueprint.post("/select")
def choose() -> Response:
    state = current_app.extensions[STATE_KEY]
    result = state["import_result"]
    if result is None:
        return redirect(url_for("import_page.show"))
    task_id, annotation_id = service.parse_case_key(request.form.get("case", ""))
    if not service.is_selectable(result, task_id, annotation_id):
        abort(400)
    case = service.case_key(task_id, annotation_id)
    state["selected_case"] = case  # the Dossier step opens for this submission
    return redirect(url_for("dossier_page.show", case=case))
