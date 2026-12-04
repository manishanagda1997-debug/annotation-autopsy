"""Results pages (app-results). Every page only reads checked source files; opening a page writes nothing."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, render_template

from annotation_autopsy.app.results.feedback import OUTCOMES
from annotation_autopsy.app.results.timeline import timeline_events

from annotation_autopsy.app.results.engine_dev import load_engine_dev, scoring_amendment
from annotation_autopsy.app.results.engine_dev_summary import load_published_summary
from annotation_autopsy.app.results.heldout import METRICS as HELDOUT_METRICS
from annotation_autopsy.app.results.heldout import load_heldout
from annotation_autopsy.app.results.rubric import MEASURES, load_rubric
from annotation_autopsy.app.results.watch import load_watch
from annotation_autopsy.app.web.cards import pick, section_cards
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("results_pages", __name__)
# The four existing human decision options of the dossier record form, in their published order.
DECISION_OPTIONS = ("uphold_reviewer_decision", "overturn_reviewer_decision", "need_more_information", "refer_for_second_review")


def _results():  # noqa: ANN202
    config = current_app.extensions[STATE_KEY]["config"]
    return config.results, config.results_catalogue


CITATION_MEASURES = ("rule_reference_validity", "fabricated_citations", "quote_fidelity", "expected_rule_recall", "citation_relevance")
PER_OUTCOME_COLUMNS = ("precision", "recall", "f1", "support")
# Every new Engine_Dev_Page entry; until all are approved the page keeps its earlier plain list of recorded figures.
ENGINE_KEYS = ("results.engine.label.macro_f1", "results.engine.label.interval", "results.engine.label.cases",
               "results.engine.label.failures", "results.engine.heading.citations", "results.engine.column.measure",
               "results.engine.column.value", "results.engine.citation.counts", "results.engine.heading.per_outcome",
               "results.engine.column.outcome_class", "results.engine.heading.confusion", "results.engine.confusion.note",
               "results.engine.column.expected", "results.engine.amendment", "results.engine.bootstrap",
               *(f"results.engine.citation.{m}" for m in CITATION_MEASURES), *(f"results.engine.column.{c}" for c in PER_OUTCOME_COLUMNS))
ENGINE_SLOTS = {"results.engine.citation.counts": {"cited": "", "quotes": "", "expected": ""},
                "results.engine.amendment": {"date": "", "summary": ""},
                "results.engine.bootstrap": {"method": "", "resamples": "", "seed": ""}}



def _engine_wording_ready(text) -> bool:  # noqa: ANN001
    """True once every Engine_Dev_Page entry is approved; the dev and held-out pages share that layout."""
    return all(pick(text, (key,), **ENGINE_SLOTS.get(key, {})) is not None for key in ENGINE_KEYS)


# Wording of the Published_Summary_Page (design section 10a); until every entry is approved the page and its link do not exist.
SUMMARY_SLOTS = {"configuration": {"name": ""}}
SUMMARY_KEYS = ("title", "label", "not_included", "not_verified", "configuration", "pending", "link")


def _summary_wording_ready(text) -> bool:  # noqa: ANN001
    own = all(pick(text, (f"results.engine.summary.{key}",), **SUMMARY_SLOTS.get(key, {})) is not None for key in SUMMARY_KEYS)
    return own and _engine_wording_ready(text) and pick(text, ("results.engine.back",)) is not None


def _seconds(ms: float) -> str:
    return f"{ms / 1000:.1f}"


def _annotator_label(view) -> str:  # noqa: ANN001
    """The labeller name of the human row, as the comparison records it for the parallel-item figures."""
    names = [who for who in (view.repeat if view is not None else {}) if who not in (view.models if view is not None else {})]
    return names[0] if names else ""


@blueprint.get("/results/rubric")
def rubric() -> str:
    results, text = _results()
    unit, view = load_rubric(results.repo_root) if results is not None else (None, None)
    return render_template(
        "results_rubric.html", text=text, unit=unit, view=view, measures=MEASURES, seconds=_seconds,
        table_heading=pick(text, ("results.rubric.heading.table",)), interval_note=pick(text, ("results.rubric.interval_note",)),
        short_interval=pick(text, ("results.rubric.interval_note",)) is not None and pick(text, ("results.rubric.interval_short",), low="", high="") is not None,
        annotator_label=_annotator_label(view),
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
    results, _ = _results()
    amendment = scoring_amendment(results.repo_root) if results is not None and shared is not None and shared.state == "loaded" else None
    summary_link = (text.render("results.engine.summary.link") if results is not None and results.engine_dev_published_summary
                    and _summary_wording_ready(text) else None)
    return render_template("results_engine_dev.html", text=text, shared=shared, views=views, amendment=amendment, summary_link=summary_link,
                           readable=_engine_wording_ready(text), citation_measures=CITATION_MEASURES, per_outcome_columns=PER_OUTCOME_COLUMNS,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.engine_dev")})


@blueprint.get("/results/engine-dev/published")
def engine_dev_published() -> str:
    results, text = _results()
    if results is None or not results.engine_dev_published_summary or not _summary_wording_ready(text):
        abort(404)
    unit, configurations = load_published_summary(results.repo_root)
    amendment = scoring_amendment(results.repo_root) if unit.state == "loaded" else None
    return render_template("results_engine_dev_summary.html", text=text, unit=unit, configurations=configurations, amendment=amendment,
                           citation_measures=CITATION_MEASURES, per_outcome_columns=PER_OUTCOME_COLUMNS,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.engine.summary.title")})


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
    return render_template("results_watch.html", text=text, unit=unit, view=view, outcomes=OUTCOMES,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.watch")})


@blueprint.get("/results/heldout")
def heldout() -> str:
    results, text = _results()
    shared, views = (load_heldout(results.repo_root, results.heldout_record_folder, results.engine_v1_commit)
                     if results is not None else (None, []))
    amendment = (scoring_amendment(results.repo_root, HELDOUT_METRICS)
                 if results is not None and shared is not None and shared.state == "loaded" else None)
    return render_template("results_heldout.html", text=text, shared=shared, views=views, amendment=amendment,
                           readable=_engine_wording_ready(text), citation_measures=CITATION_MEASURES, per_outcome_columns=PER_OUTCOME_COLUMNS,
                           **page(current_app, "results", "title.select") | {"page_title": text.render("results.title.heldout")})


def _plain(text, title_key: str) -> dict:  # noqa: ANN001
    return page(current_app, "results", "title.select") | {"page_title": text.render(title_key)}


@blueprint.get("/")
def home() -> str:
    _, text = _results()
    return render_template("home.html", text=text, line=pick(text, ("results.home.line", "results.home.intro")),
                           autopsy_text=pick(text, ("results.home.card.autopsy.simple", "results.home.card.autopsy.text")),
                           watch_text=pick(text, ("results.home.card.watch.text",)), **_plain(text, "results.title.home"))


@blueprint.get("/autopsy")
def autopsy() -> str:
    _, text = _results()
    return render_template("section.html", text=text, section="autopsy", cards=section_cards(text, "autopsy"),
                           **_plain(text, "results.nav.section.autopsy"))


@blueprint.get("/watch")
def watch_section() -> str:
    _, text = _results()
    live_text = current_app.extensions[STATE_KEY]["config"].live_catalogue
    return render_template("section.html", text=text, section="watch", cards=section_cards(text, "watch", live_text),
                           **_plain(text, "results.nav.section.watch"))


@blueprint.get("/autopsy/how-it-works")
def how_autopsy() -> str:
    config = current_app.extensions[STATE_KEY]["config"]
    _, text = _results()
    actions = [config.catalogue.render(f"decision.{name}") for name in DECISION_OPTIONS]
    return render_template("results_how_autopsy.html", text=text, actions=actions, **_plain(text, "results.nav.how_it_works"))

@blueprint.get("/watch/how-it-works")
def how_it_works() -> str:
    _, text = _results()
    return render_template("results_how_it_works.html", text=text, **_plain(text, "results.title.how_it_works"))


@blueprint.get("/watch/timeline")
def timeline() -> str:
    results, text = _results()
    unit, view = load_watch(results.repo_root) if results is not None else (None, None)
    events = timeline_events(view.observations) if view is not None else []
    return render_template("results_timeline.html", text=text, unit=unit, events=events, **_plain(text, "results.title.timeline"))
