"""Cards of the two section pages and wording that falls back to older approved text until a proposal is approved.

A card whose title or description has no approved wording is left out, never shown as proposed wording.
"""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.messages import BlockedMessageError, Catalogue


def pick(text: Catalogue, keys: tuple[str, ...], **values: object) -> str | None:
    """The first of ``keys`` whose wording is approved, or None."""
    for key in keys:
        try:
            return text.render(key, **values)
        except BlockedMessageError:
            continue
    return None


# A label whose new wording is proposed keeps its approved wording until the new one is approved (Select table and dossier).
RENAMED = {"reviewer_decision": "results.select.column.qc_decision"}


@dataclass(frozen=True)
class Card:
    title: str
    description: str
    endpoint: str


# (title keys, description keys, endpoint): the first approved key of each list is used.
AUTOPSY_CARDS = (
    (("results.nav.import",), ("results.section.desc.import_files", "results.section.desc.import"), "import_page.show"),
    (("results.nav.engine_dev",), ("results.section.desc.engine_dev",), "results_pages.engine_dev"),
    (("results.nav.rubric",), ("results.section.desc.rubric",), "results_pages.rubric"),
    (("results.nav.heldout",), ("results.section.desc.heldout",), "results_pages.heldout"),
    (("results.nav.how_it_works",), ("results.section.desc.how_autopsy",), "results_pages.how_autopsy"),
)
WATCH_CARDS = (
    (("results.nav.watch_report",), ("results.section.desc.watch_report",), "results_pages.watch"),
    (("results.nav.timeline_example", "results.nav.timeline"), ("results.section.desc.timeline",), "results_pages.timeline"),
    (("results.nav.how_it_works",), ("results.section.desc.how_watch",), "results_pages.how_it_works"),
    (("results.nav.feedback",), ("results.section.desc.feedback",), "feedback_pages.feedback"),
    (("results.nav.rule_review",), ("results.section.desc.rule_review",), "feedback_pages.rules"),
)
SECTION_CARDS = {"autopsy": AUTOPSY_CARDS, "watch": WATCH_CARDS}


def section_cards(text: Catalogue, section: str, live_text: Catalogue | None = None) -> list[Card]:
    cards = []
    for titles, descriptions, endpoint in SECTION_CARDS[section]:
        title, description = pick(text, titles), pick(text, descriptions)
        if title is not None and description is not None:
            cards.append(Card(title, description, endpoint))
    if section == "watch" and live_text is not None:  # the Live_Session_Page, with wording from the live catalogue
        title, description = pick(live_text, ("live.nav.title",)), pick(live_text, ("live.nav.description",))
        if title is not None and description is not None:
            cards.append(Card(title, description, "live_pages.session_index"))
    return cards
