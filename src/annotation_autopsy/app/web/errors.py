"""Plain error pages for HTTP errors. They show no request data and name no person."""

from __future__ import annotations

from flask import Flask, render_template
from werkzeug.exceptions import HTTPException

from annotation_autopsy.app.web.layout import STATE_KEY, page

HANDLED = (400, 404, 405, 413, 500)


def register_error_handlers(app: Flask) -> None:
    def handle(error: HTTPException | Exception) -> tuple[str, int]:
        code = error.code if isinstance(error, HTTPException) and error.code else 500
        catalogue = app.extensions[STATE_KEY]["config"].catalogue
        context = page(app, "none", "title.error")
        return render_template("http_error.html", heading=catalogue.render("title.error"), back_link=catalogue.render("link.back_to_select"), **context), code

    for code in HANDLED:
        app.register_error_handler(code, handle)
