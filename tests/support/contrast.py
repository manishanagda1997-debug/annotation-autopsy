"""WCAG 2.2 contrast ratios for the colours defined as CSS custom properties in the stylesheet."""

from __future__ import annotations

import re

_VARIABLE = re.compile(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;")


def css_colours(css: str) -> dict[str, str]:
    """``{variable name: #rrggbb}`` for every hex colour custom property."""
    return {name: value.lower() for name, value in _VARIABLE.findall(css)}


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def ratio(foreground: str, background: str) -> float:
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)
