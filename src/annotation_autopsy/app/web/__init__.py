"""The Flask web layer. Routes call the case service; templates read only view model records.

``create_app`` builds the app from an ``AppConfig``. The app keeps the current import result in memory,
for one local user. It writes no file except decision files, through the service.
"""

from __future__ import annotations

from flask import Flask

from annotation_autopsy.app.web.config import AppConfig
from annotation_autopsy.app.web.errors import register_error_handlers, register_pending_wording_handler
from annotation_autopsy.app.web.forms import install_token
from annotation_autopsy.app.web.jinja_env import configure_jinja
from annotation_autopsy.app.web.layout import STATE_KEY


def create_app(config: AppConfig) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = config.max_upload_bytes
    app.extensions[STATE_KEY] = {"config": config, "import_result": None, "selected_case": None}
    configure_jinja(app)
    install_token(app)
    register_error_handlers(app)
    register_pending_wording_handler(app)

    from annotation_autopsy.app.web import routes_decision, routes_dossier, routes_feedback, routes_import, routes_live, routes_results, routes_select

    app.register_blueprint(routes_import.blueprint)
    app.register_blueprint(routes_select.blueprint)
    app.register_blueprint(routes_dossier.blueprint)
    app.register_blueprint(routes_decision.blueprint)
    app.register_blueprint(routes_results.blueprint)
    app.register_blueprint(routes_feedback.blueprint)
    app.register_blueprint(routes_live.blueprint)
    routes_live.install(app)

    return app
