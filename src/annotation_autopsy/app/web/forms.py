"""Form token: every POST must carry the per-process token. Values are compared in constant time."""

from __future__ import annotations

import hmac
import secrets

from flask import Flask, abort, request

TOKEN_FIELD = "form_token"
_KEY = "autopsy_form_token"
# Paths that carry no form token because they are not browser forms. The Live_Receiver paths are registered here: they
# are called by the extension with JSON, and are guarded by their own Origin, Session_Token and body checks.
EXEMPT_KEY = "autopsy_form_token_exempt_paths"


def install_token(app: Flask) -> None:
    app.extensions[_KEY] = secrets.token_urlsafe(32)

    @app.context_processor
    def _token() -> dict[str, str]:
        return {"form_token": app.extensions[_KEY], "token_field": TOKEN_FIELD}

    @app.before_request
    def _check() -> None:
        if request.method == "POST" and request.path not in app.extensions.get(EXEMPT_KEY, ()):
            sent = request.form.get(TOKEN_FIELD, "")
            if not hmac.compare_digest(sent, app.extensions[_KEY]):
                abort(400)
