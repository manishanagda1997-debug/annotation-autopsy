"""Import screen (requirement 2). The route passes files to the importer port and shows the import view."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from werkzeug.wrappers import Response

from annotation_autopsy.app import service
from annotation_autopsy.app.import_result import FILE_ROLES, ImportContractError
from annotation_autopsy.app.web.layout import STATE_KEY, page

blueprint = Blueprint("import_page", __name__)


@blueprint.get("/import")
def show() -> str:
    state = current_app.extensions[STATE_KEY]
    config = state["config"]
    catalogue = config.catalogue
    result = state["import_result"]
    return render_template(
        "import.html",
        view=service.import_view(result, catalogue) if result is not None else None,
        accepts_files=getattr(config.importer, "accepts_files", True),
        file_inputs=[(role, catalogue.render(f"role.{role}")) for role in FILE_ROLES],
        submit_label=catalogue.render("button.import"),
        heading=catalogue.render("heading.import"),
        files_heading=catalogue.render("heading.import_files"),
        labels={key: catalogue.render(f"label.{key}") for key in ("missing_fields", "rejected_columns")},
        join_heading=catalogue.render("heading.join_counts"),
        guideline_heading=catalogue.render("heading.guideline_versions"),
        select_link=catalogue.render("step.select"),
        **page(current_app, "import", "title.import"),
    )


@blueprint.post("/import")
def run() -> Response:
    state = current_app.extensions[STATE_KEY]
    files = {role: request.files[role].read() for role in FILE_ROLES if role in request.files and request.files[role].filename}
    try:
        state["import_result"] = state["config"].importer.run(files)
    except ImportContractError:
        abort(400)
    state["selected_case"] = None  # a new import starts a new selection
    return redirect(url_for("import_page.show"))
