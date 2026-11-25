"""Form token: every POST must carry the per-process token. Values are compared in constant time."""

from __future__ import annotations

import hmac
import secrets

from flask import Flask, abort, request

TOKEN_FIELD = "form_token"
_KEY = "autopsy_form_token"


def install_token(app: Flask) -> None:
    app.extensions[_KEY] = secrets.token_urlsafe(32)

    @app.context_processor
    def _token() -> dict[str, str]:
        return {"form_token": app.extensions[_KEY], "token_field": TOKEN_FIELD}

    @app.before_request
    def _check() -> None:
        if request.method == "POST":
            sent = request.form.get(TOKEN_FIELD, "")
            if not hmac.compare_digest(sent, app.extensions[_KEY]):
                abort(400)
