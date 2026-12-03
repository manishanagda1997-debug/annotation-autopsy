"""Outcome form, feedback list and rule review (app-results Requirement 4). POST uses the app's CSRF token."""

from __future__ import annotations

import hashlib
import secrets

from flask import Blueprint, abort, current_app, render_template, request

from annotation_autopsy.app.results.feedback import FEEDBACK_OUTCOME, OUTCOMES, feedback_list, rule_review, submit
from annotation_autopsy.app.results.store import Store, StoreError, store_problems
from annotation_autopsy.app.results.watch import load_watch
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("feedback_pages", __name__)
CASE_TYPES = ("accurate_event_legitimate_explanation", "inappropriate_interpretation", "incorrectly_recorded_or_attributed",
              "cannot_assess_missing_context")
REASONS = ("permitted_reference_material", "assistive_input", "reading_instructions", "task_design", "collector_fault", "other")
OWNER_REF = hashlib.sha256(b"aa.app.person|owner").hexdigest()


def _context():  # noqa: ANN202
    config = current_app.extensions[STATE_KEY]["config"]
    return config.results, config.results_catalogue


def _store(results) -> Store | None:  # noqa: ANN001
    if results is None or store_problems(results.protected_store, results.repo_root):
        return None
    return Store(root=results.protected_store, repo_root=results.repo_root, actor_ref=OWNER_REF)


def _flags(results) -> dict:  # noqa: ANN001
    unit, view = load_watch(results.repo_root) if results is not None else (None, None)
    if view is None:
        return {}
    return {f.flag_ref: f for entry in view.report.annotator_reports for f in entry.flags}


def _page(text, key: str) -> dict:  # noqa: ANN001
    return page(current_app, "results", "title.select") | {"page_title": text.render(key)}


def _preselected() -> str | None:
    """An alert-card link may preselect one of the four Stage 6 outcomes; any other value preselects nothing."""
    choice = request.args.get("choice")
    return choice if choice in OUTCOMES else None


@blueprint.route("/results/watch/<flag_ref>/outcome", methods=["GET", "POST"])
def outcome(flag_ref: str) -> str:
    results, text = _context()
    flags = _flags(results)
    flag = flags.get(flag_ref)  # looked up in the validated report, never a path
    if flag is None:
        abort(404)
    store = _store(results)
    result = None
    if request.method == "POST":
        if store is None:
            abort(409)
        chosen = request.form.get("outcome", "")
        if chosen not in OUTCOMES:
            abort(400)
        feedback = []
        if chosen == "concern_not_supported" and request.form.get("case_type"):
            case_type, reason = request.form.get("case_type", ""), request.form.get("reason_category", "")
            if case_type not in CASE_TYPES or reason not in REASONS:
                abort(400)
            feedback.append({"case_type": case_type, "reason_category": reason, "note": request.form.get("note", "").strip()})
        result = submit(store, flags, flag_ref, chosen, request.form.get("written_reason", "").strip() or None, OWNER_REF,
                        "reviewer", request.form.get("submission_key", ""), feedback,
                        correction=request.form.get("correction") == "yes")
    return render_template("results_outcome_form.html", text=text, feedback_outcome=FEEDBACK_OUTCOME, preselected=_preselected(), flag=flag, store_ready=store is not None, result=result,
                           outcomes=OUTCOMES, case_types=CASE_TYPES, reasons=REASONS, submission_key=secrets.token_hex(16),
                           **_page(text, "results.title.outcome"))


@blueprint.get("/results/feedback")
def feedback() -> str:
    results, text = _context()
    store = _store(results)
    items, problem = [], None
    if store is not None:
        try:
            items = feedback_list(store)
        except StoreError as error:
            problem = str(error)
    return render_template("results_feedback.html", text=text, items=items, store_ready=store is not None, problem=problem,
                           **_page(text, "results.title.feedback"))


@blueprint.get("/results/rule-review")
def rules() -> str:
    results, text = _context()
    store = _store(results)
    review, problem = None, None
    if store is not None:
        try:
            review = rule_review(store)
        except Exception as error:  # noqa: BLE001 - a store or rule-record failure shows the error state, never content
            problem = type(error).__name__ + ": " + str(error).split(":")[0]
    return render_template("results_rule_review.html", text=text, review=review, store_ready=store is not None, problem=problem,
                           **_page(text, "results.title.rule_review"))
