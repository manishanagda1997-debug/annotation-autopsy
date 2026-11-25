"""A small accessibility checker for rendered pages, built on the standard-library HTML parser.

It checks the basics of requirement 18 that markup can show: one h1, heading order, landmarks, page
title and language, skip link first, labelled inputs, no positive tabindex, no click handlers on
non-controls, an announced error region, and text alternatives for images. It is not a full audit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

FOCUSABLE = {"a", "button", "input", "select", "textarea", "summary"}
CONTROLS = {"a", "button", "input", "select", "textarea", "summary", "details"}
LANDMARKS = ("header", "nav", "main", "footer")


@dataclass
class _State:
    headings: list[int] = field(default_factory=list)
    tags: set[str] = field(default_factory=set)
    title: str = ""
    lang: str | None = None
    first_focusable: tuple[str, dict[str, str]] | None = None
    ids: set[str] = field(default_factory=set)
    label_for: set[str] = field(default_factory=set)
    inputs: list[dict[str, str]] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    live_regions: int = 0
    error_regions: int = 0
    label_depth: int = 0


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.s = _State()
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        s = self.s
        s.tags.add(tag)
        if "id" in a:
            s.ids.add(a["id"])
        if tag == "html":
            s.lang = a.get("lang")
        if tag == "title":
            self._in_title = True
        if len(tag) == 2 and tag[0] == "h" and tag[1].isdigit():
            s.headings.append(int(tag[1]))
        if tag == "label":
            s.label_depth += 1
            if a.get("for"):
                s.label_for.add(a["for"])
        if tag in {"input", "select", "textarea"} and a.get("type") not in {"hidden", "submit", "button"}:
            s.inputs.append({**a, "_wrapped": "1" if s.label_depth else ""})
        tabindex = a.get("tabindex")
        if tabindex is not None and tabindex.lstrip("-").isdigit() and int(tabindex) > 0:
            s.findings.append(f"positive tabindex on <{tag}>")
        if "onclick" in a and tag not in CONTROLS:
            s.findings.append(f"click handler on non-control <{tag}>")
        if tag == "img" and "alt" not in a:
            s.findings.append("<img> without alt")
        if a.get("aria-live") or a.get("role") in {"status", "alert"}:
            s.live_regions += 1
        if a.get("role") == "alert":
            s.error_regions += 1
        is_focusable = tag in FOCUSABLE and not (tag == "input" and a.get("type") == "hidden") and not (tag == "a" and "href" not in a)
        if (is_focusable or (tabindex is not None and tabindex.isdigit())) and s.first_focusable is None:
            s.first_focusable = (tag, a)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag == "label":
            self.s.label_depth = max(0, self.s.label_depth - 1)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.s.title += data


def check(page: str, *, expect_error: bool = False) -> list[str]:
    """Findings for one rendered page. An empty list means every basic passed."""
    parser = _Parser()
    parser.feed(page)
    s = parser.s
    findings = list(s.findings)
    if s.headings.count(1) != 1:
        findings.append(f"expected one h1, found {s.headings.count(1)}")
    previous = 0
    for level in s.headings:
        if previous and level > previous + 1:
            findings.append(f"heading level skips from h{previous} to h{level}")
        previous = level
    for landmark in LANDMARKS:
        if landmark not in s.tags:
            findings.append(f"missing <{landmark}> landmark")
    if not s.title.strip():
        findings.append("missing page title")
    if not s.lang:
        findings.append("missing lang on <html>")
    first = s.first_focusable
    if first is None or first[0] != "a" or first[1].get("href") != "#main" or "main" not in s.ids:
        findings.append("skip link to #main is not the first focusable element")
    for item in s.inputs:
        labelled = item.get("id") in s.label_for or item.get("aria-label") or item.get("aria-labelledby") or item.get("_wrapped")
        if not labelled:
            findings.append(f"unlabelled input name={item.get('name', '?')}")
    if expect_error and s.error_regions == 0:
        findings.append("error page has no announced error region (role=alert)")
    return findings
