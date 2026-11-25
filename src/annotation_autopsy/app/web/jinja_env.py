"""Jinja2 settings: autoescape on for every template and strict undefined names (a typo fails loudly)."""

from __future__ import annotations

import jinja2
from flask import Flask


def configure_jinja(app: Flask) -> None:
    app.jinja_env.undefined = jinja2.StrictUndefined
    app.jinja_env.autoescape = True
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True
