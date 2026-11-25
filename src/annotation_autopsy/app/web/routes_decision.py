"""Recording a human decision (requirement 22): form, confirmation step, record step.

The decision is recorded only through this explicit flow. The recommended action plays no part in it.
The record step obtains the dossier again and refuses (E7) when its bytes changed.
"""

from __future__ import annotations

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from annotation_autopsy.app import service
from annotation_autopsy.app.decision_file import DecisionRefused, Recorded
from annotation_autopsy.app.vm_decision import build_confirm, build_decision_form
from annotation_autopsy.app.web.layout import STATE_KEY, page
from annotation_autopsy.app.web.routes_dossier import render_outcome

blueprint = Blueprint("decision_page", __name__)


def _open(case: str) -> tuple[object, str | None, str]:
    state = current_app.extensions[STATE_KEY]
    config = state["config"]
    task_id, annotation_id = service.parse_case_key(case)
    outcome = service.open_case(config.provider, state["import_result"], task_id, annotation_id, config.decisions_dir, config.catalogue, config.guideline_lookup)
    return outcome, task_id, annotation_id or ""


@blueprint.get("/dossier/<path:case>/decision")
def form(case: str) -> tuple[str, int] | Response | str:
    state = current_app.extensions[STATE_KEY]
    if state["import_result"] is None:
        return redirect(url_for("import_page.show"))
    outcome, _, _ = _open(case)
    if not isinstance(outcome, service.CaseView):
        return render_outcome(outcome, case)
    view = build_decision_form(outcome.view.human_decision.state, state["config"].catalogue)
    return render_template("decision_form.html", form=view, case=case, dossier_sha256=outcome.dossier_sha256, **page(current_app, "dossier", "title.decision_form"))


@blueprint.post("/dossier/<path:case>/decision/confirm")
def confirm(case: str) -> str | tuple[str, int] | Response:
    state = current_app.extensions[STATE_KEY]
    if state["import_result"] is None:
        return redirect(url_for("import_page.show"))
    outcome, _, _ = _open(case)
    if not isinstance(outcome, service.CaseView):
        return render_outcome(outcome, case)
    try:
        view = build_confirm(outcome.dossier_id, request.form.get("decision", ""), request.form.get("role", ""), request.form.get("rationale", ""), state["config"].catalogue)
    except ValueError:
        abort(400)
    return render_template("decision_confirm.html", confirm=view, case=case, dossier_sha256=request.form.get("dossier_sha256", ""), **page(current_app, "dossier", "title.decision_confirm"))


@blueprint.post("/dossier/<path:case>/decision/record")
def record(case: str) -> Response | tuple[str, int]:
    state = current_app.extensions[STATE_KEY]
    if state["import_result"] is None:
        return redirect(url_for("import_page.show"))
    config = state["config"]
    task_id, annotation_id = service.parse_case_key(case)
    rationale = request.form.get("rationale", "").strip() or None
    outcome = service.submit_decision(
        config.provider,
        state["import_result"],
        task_id,
        annotation_id,
        request.form.get("dossier_sha256", ""),
        request.form.get("decision", ""),
        request.form.get("role", ""),
        rationale,
        config.decisions_dir,
        config.catalogue,
    )
    if isinstance(outcome, Recorded):
        return redirect(url_for("dossier_page.show", case=case, recorded="1"))
    if isinstance(outcome, DecisionRefused):
        abort(400)
    return render_outcome(outcome, case)
