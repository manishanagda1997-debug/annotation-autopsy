"""Results pages (app-results). Every page only reads checked source files; opening a page writes nothing."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, render_template

from annotation_autopsy.app.results.engine_dev import load_engine_dev
from annotation_autopsy.app.results.heldout import load_heldout
from annotation_autopsy.app.results.rubric import MEASURES, load_rubric
from annotation_autopsy.app.results.watch import load_watch
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("results_pages", __name__)


def _results():  # noqa: ANN202
    config = current_app.extensions[STATE_KEY]["config"]
    return config.results, config.results_catalogue


def _seconds(ms: float) -> str:
    return f"{ms / 1000:.1f}"


@blueprint.get("/results/rubric")
def rubric() -> str:
    results, text = _results()
    unit, view = load_rubric(results.repo_root) if results is not None else (None, None)
    return render_template(
        "results_rubric.html", text=text, unit=unit, view=view, measures=MEASURES, seconds=_seconds,
        **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.rubric")})


def _engine():  # noqa: ANN202
    results, text = _results()
    if results is None:
        return text, None, []
    shared, views = load_engine_dev(results.repo_root, results.engine_dev_record_folder, results.engine_dev_output_folder)
    return text, shared, views


@blueprint.get("/results/engine-dev")
def engine_dev() -> str:
    text, shared, views = _engine()
    return render_template("results_engine_dev.html", text=text, shared=shared, views=views,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.engine_dev")})


@blueprint.get("/results/engine-dev/<configuration>/<case_id>")
def engine_case(configuration: str, case_id: str) -> str:
    text, shared, views = _engine()
    view = next((v for v in views if v.name == configuration and v.unit.state == "loaded"), None)
    case = view.cases.get(case_id) if view is not None else None  # looked up in the validated index, never a path
    if case is None:
        abort(404)
    return render_template("results_engine_case.html", text=text, configuration=configuration, case=case,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.engine_case")})


@blueprint.get("/results/watch")
def watch() -> str:
    results, text = _results()
    unit, view = load_watch(results.repo_root) if results is not None else (None, None)
    return render_template("results_watch.html", text=text, unit=unit, view=view,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.watch")})


@blueprint.get("/results/heldout")
def heldout() -> str:
    results, text = _results()
    shared, views = (load_heldout(results.repo_root, results.heldout_record_folder, results.engine_v1_commit)
                     if results is not None else (None, []))
    return render_template("results_heldout.html", text=text, shared=shared, views=views,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.heldout")})
