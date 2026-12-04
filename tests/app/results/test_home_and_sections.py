"""Stage 11 task 8a: home page, two sections, constructed timeline and alert cards (synthetic data only)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE, ENTRIES, RESULTS_CATALOGUE
from annotation_autopsy.app.results.timeline import timeline_events
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config
from annotation_autopsy.watch.formats import validate_record
from annotation_autopsy.watch.identity import References, Salt
from annotation_autopsy.watch.report import generate, write_outputs
from tests.app.test_stylesheet import MOTION_DECLARATION, STATIC, all_css, split_motion
from tests.fixtures.watch_stage5 import review_for, write_stage5

REFS = References(Salt("made-up-test-salt-GGGGGGGGGGGGGGGGGGGGGGGGGGGG"), "v1")
OUTCOME_VALUES = ("under_investigation", "concern_supported", "concern_not_supported", "inconclusive")
TOP_LEVEL = ("/results/engine-dev", "/results/rubric", "/results/heldout", "/results/watch", "/watch/timeline", "/results/feedback",
             "/results/rule-review")


def _app(tmp_path: Path, catalogue: Catalogue):  # noqa: ANN202
    root = tmp_path / "repo"
    if not root.exists():
        write_stage5(root)
        write_outputs(root, generate(root, REFS, lambda: datetime(2026, 12, 4, tzinfo=timezone.utc), review_for(root)))
    store = tmp_path / "store"
    store.mkdir(mode=0o700, exist_ok=True)
    os.chmod(store, 0o700)
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results=ResultsConfig(repo_root=root, protected_store=store),
                     results_catalogue=catalogue)
    return create_app(config).test_client(), root, store


@pytest.fixture
def env(tmp_path: Path):  # noqa: ANN201
    return _app(tmp_path, DEV_RESULTS_CATALOGUE)


def get(client, url: str) -> str:  # noqa: ANN001
    response = client.get(url)
    assert response.status_code == 200, url
    return response.get_data(as_text=True)


def main_of(html: str) -> str:
    return html.split('<main id="main" tabindex="-1">', 1)[1].split("</main>", 1)[0]


def header_of(html: str) -> str:
    return html.split('<header class="top-bar">', 1)[1].split("</header>", 1)[0]


def hrefs(html: str) -> list[str]:
    return re.findall(r'href="([^"]+)"', html)


def tree(folder: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(folder)): (p.stat().st_mtime_ns, p.stat().st_size) for p in folder.rglob("*")}


# ---------------------------------------------------------------- home and cards


def test_home_has_two_product_cards_linking_to_their_sections(env) -> None:  # noqa: ANN001
    client, _, _ = env
    cards = re.findall(r'<a class="product-card" href="([^"]+)">(.*?)</a>', get(client, "/"), flags=re.S)
    assert [href for href, _ in cards] == ["/autopsy", "/watch"]
    assert "Annotation Autopsy" in cards[0][1] and "AI and Behaviour Watch" in cards[1][1]
    assert get(client, "/autopsy") and get(client, "/watch")


def test_cards_are_keyboard_links_with_original_drawings(env) -> None:  # noqa: ANN001
    client, _, _ = env
    cards = re.findall(r'<a class="product-card" href="[^"]+">(.*?)</a>', get(client, "/"), flags=re.S)
    for body in cards:
        assert "<a " not in body and "<button" not in body and "tabindex" not in body  # one plain link per card
        assert re.search(r'<svg class="card-drawing"[^>]*aria-hidden="true" focusable="false"', body)
        assert "<image" not in body and "<img" not in body and "base64" not in body and "kiro" not in body.lower()
        assert "<h2>" in body and body.count("<p>") == 1


def test_card_focus_keeps_visible_focus_ring() -> None:
    css = all_css()
    assert "outline: 3px solid var(--focus)" in re.search(r":focus-visible\s*\{([^}]*)\}", css["app.css"]).group(1)
    card = re.search(r"\.product-card:hover,\s*\.product-card:focus-visible\s*\{([^}]*)\}", css["theme.css"]).group(1)
    assert "outline" not in card and "transform: translateY(-4px)" in card
    for name, text in css.items():
        assert not re.search(r"outline\s*:\s*(none|0)\b", text), name


def test_card_transition_only_under_reduced_motion_no_preference() -> None:
    outside, [inner] = split_motion(all_css()["theme.css"])
    assert "transition" not in outside
    assert re.search(r"\.product-card\s*\{\s*transition: transform 150ms ease-out, border-color 150ms ease-out;\s*\}", inner)


def test_mascot_float_only_under_reduced_motion_no_preference_within_limits() -> None:
    outside, [inner] = split_motion(all_css()["theme.css"])
    assert not MOTION_DECLARATION.search(outside) and "@keyframes" not in outside
    assert re.search(r"\.ghost-float\s*\{\s*animation: ghost-float 3\.6s ease-in-out infinite;\s*\}", inner)
    frames = inner.split("@keyframes ghost-float", 1)[1]
    assert re.findall(r"translateY\(([^)]*)\)", frames) == ["0", "-6px"]
    clearance = re.search(r"\.ghost-box\s*\{([^}]*)\}", outside).group(1)
    assert int(re.search(r"padding-top:\s*(\d+)px", clearance).group(1)) >= 6 and "overflow: visible" in clearance


def test_stylesheets_reject_any_other_animation_or_transition() -> None:
    for bad in ("a { animation-name: x; }", "a { transition-duration: 1s; }", "a { animation: x 1s; }", "@keyframes x { to { top: 0; } }",
                "a { transition: color 1s; }"):
        outside, _ = split_motion(bad)
        assert MOTION_DECLARATION.search(outside) or "@keyframes" in outside, bad
    assert sorted(p.name for p in STATIC.glob("*.css")) == ["app.css", "theme.css"]  # every stylesheet is checked


# ---------------------------------------------------------------- navigation


def test_existing_import_select_dossier_flow_unchanged(env) -> None:  # noqa: ANN001
    client, _, _ = env
    html = get(client, "/import")
    assert '<ol class="steps">' in html and 'aria-current="step"' in html
    assert "section-nav" not in html and "Available after" not in html


def test_one_main_navigation_row_with_exactly_three_items(env) -> None:  # noqa: ANN001
    client, _, _ = env
    for url in ("/", "/autopsy", "/watch", "/results/watch", "/results/rubric", "/import", "/watch/timeline"):
        header = header_of(get(client, url))
        assert header.count("<nav") == 1 and "<ol" not in header, url
        assert re.findall(r"<li><a href=\"([^\"]+)\"[^>]*>([^<]+)</a></li>", header) == [
            ("/", "Home"), ("/autopsy", "Annotation Autopsy"), ("/watch", "AI and Behaviour Watch")], url
    assert 'href="/watch" aria-current="page"' in header_of(get(client, "/results/watch"))
    assert 'href="/autopsy" aria-current="page"' in header_of(get(client, "/import"))
    assert 'href="/" aria-current="page"' in header_of(get(client, "/"))


def test_section_pages_use_cards_not_link_lists(env) -> None:  # noqa: ANN001
    client, _, _ = env
    autopsy = re.findall(r'<a class="nav-card" href="([^"]+)">', main_of(get(client, "/autopsy")))
    watch = re.findall(r'<a class="nav-card" href="([^"]+)">', main_of(get(client, "/watch")))
    assert autopsy == ["/import", "/results/engine-dev", "/results/rubric", "/results/heldout", "/autopsy/how-it-works"]
    assert watch == ["/results/watch", "/watch/timeline", "/watch/how-it-works", "/results/feedback", "/results/rule-review", "/watch/live"]
    assert "section-links" not in main_of(get(client, "/autopsy"))


def test_a_card_with_unapproved_wording_is_left_out(tmp_path: Path) -> None:
    pending = Catalogue(tuple(replace(e, status="blocked") if e.key == "results.nav.how_it_works" else e for e in ENTRIES))
    client, _, _ = _app(tmp_path, pending)
    assert "/autopsy/how-it-works" not in main_of(get(client, "/autopsy"))
    assert "/watch/how-it-works" not in main_of(get(client, "/watch"))
    assert re.findall(r'<a class="nav-card" href="([^"]+)">', main_of(get(client, "/watch")))[:2] == ["/results/watch", "/watch/timeline"]


def test_every_results_page_reachable_from_home_in_two_steps(env) -> None:  # noqa: ANN001
    client, _, _ = env
    reached = set()
    for section in [h for h in hrefs(main_of(get(client, "/"))) if h in ("/autopsy", "/watch")]:
        page = get(client, section)
        reached |= set(hrefs(main_of(page))) | set(hrefs(header_of(page)))
    assert set(TOP_LEVEL) <= reached
    for url in TOP_LEVEL:
        assert 'href="/"' in header_of(get(client, url)), url


# ---------------------------------------------------------------- constructed timeline


def _observations(root: Path):  # noqa: ANN202
    return json.loads((root / "results/watch_report/constructed_observations.json").read_text(encoding="utf-8"))


def test_timeline_lists_constructed_events_in_time_order(env) -> None:  # noqa: ANN001
    _, root, _ = env
    data = _observations(root)
    times = ["2026-12-03T10:00:09Z", "2026-12-03T10:00:01Z", "2026-12-03T10:00:05Z", "2026-12-03T10:00:03Z"]
    for o, t in zip(data["observations"], times):
        if o["kind"] == "focus_interval":
            o["start"], o["end"] = t, t
        else:
            o["observed_at"] = t
    events = timeline_events(validate_record(data))
    assert [e.time for e in events] == sorted(times[: len(events)])


def test_timeline_renders_kind_time_and_task_expectation(env) -> None:  # noqa: ANN001
    client, root, _ = env
    main = main_of(get(client, "/watch/timeline"))
    expected_label = {"expected": "Expected for this task", "not_expected": "Not expected for this task", "unknown": "Unknown",
                      "unavailable": "Unavailable"}
    observations = _observations(root)["observations"]
    assert main.count('<li class="timeline-event') == len(observations)
    for o in observations:
        assert f'<time datetime="{o.get("start") or o["observed_at"]}">' in main
        assert expected_label[o["task_expectation"]] in main
        kind_text = {"focus_interval": "Focus interval:", "service_match": "Listed AI-service match:", "paste_event": "Paste:"}[o["kind"]]
        assert kind_text in main
    if any(o["kind"] == "focus_interval" and o["reason"] == "window_blur" for o in observations):
        assert "the window lost focus while the task page remained visible" in main


def test_timeline_is_labelled_constructed_and_shows_no_url_title_domain_or_clipboard(env) -> None:  # noqa: ANN001
    client, _, _ = env
    main = main_of(get(client, "/watch/timeline"))
    assert "This is a constructed example. It was not observed from any person" in main
    lowered = main.lower()
    assert "http" not in lowered and "://" not in lowered and "clipboard" not in lowered and "<title" not in lowered
    assert not re.search(r"\b[a-z0-9-]+\.(com|org|net|ai|io|dev)\b", lowered)  # no domain


def test_timeline_has_no_flag_or_annotator_reference_and_no_link_to_flags(env) -> None:  # noqa: ANN001
    client, root, _ = env
    main = main_of(get(client, "/watch/timeline"))
    assert not re.search(r"[0-9a-f]{12,}", main)
    assert not [h for h in hrefs(main) if h.startswith("/results/watch")]
    report = json.loads((root / "results/watch_report/watch_report.json").read_text(encoding="utf-8"))
    for entry in report["annotator_reports"]:
        assert entry["annotator_ref"][:12] not in main
        for flag in entry["flags"]:
            assert flag["flag_ref"][:12] not in main


# ---------------------------------------------------------------- alert cards and outcome actions


def _cards(client) -> list[str]:  # noqa: ANN001
    return re.findall(r'<article class="alert-card">(.*?)</article>', get(client, "/results/watch"), flags=re.S)


def test_alert_cards_list_evidence_supports_and_limits(env) -> None:  # noqa: ANN001
    client, root, _ = env
    report = json.loads((root / "results/watch_report/watch_report.json").read_text(encoding="utf-8"))
    flags = [f for e in report["annotator_reports"] for f in e["flags"]]
    cards = _cards(client)
    assert flags and len(cards) == len(flags)
    for card in cards:
        for heading in ("Evidence metrics", "What the signal supports", "What it cannot establish", "Outcome status: "):
            assert heading in card
    for flag in flags:
        card = next(c for c in cards if flag["flag_ref"][:12] in c)
        assert all(f"<code>{k}</code>" in card for k in flag["evidence_metrics"])


def test_alert_cards_offer_all_four_stage6_outcomes(env) -> None:  # noqa: ANN001
    client, _, _ = env
    for card in _cards(client):
        choices = re.findall(r'href="/results/watch/[0-9a-f]{64}/outcome\?choice=([a-z_]+)"', card)
        assert choices == list(OUTCOME_VALUES)
        assert "Awaiting a human outcome" in card


def test_alert_actions_open_outcome_form_preselected_without_submitting(env) -> None:  # noqa: ANN001
    client, _, store = env
    card = _cards(client)[0]
    before = tree(store)
    for value in OUTCOME_VALUES:
        link = re.search(rf'href="(/results/watch/[0-9a-f]{{64}}/outcome\?choice={value})"', card).group(1)
        form = get(client, link)
        assert re.findall(r'value="([a-z_]+)" checked', form) == [value]
        assert '<form method="post"' in form
    assert tree(store) == before


def test_unknown_preselection_is_ignored(env) -> None:  # noqa: ANN001
    client, _, _ = env
    link = re.search(r'href="(/results/watch/[0-9a-f]{64}/outcome)\?choice=', _cards(client)[0]).group(1)
    for bad in ("approved", "CONCERN_SUPPORTED", "", "awaiting_human_outcome"):
        assert " checked" not in get(client, f"{link}?choice={bad}")


def test_outcome_link_get_writes_nothing_to_protected_store(env) -> None:  # noqa: ANN001
    client, _, store = env
    before = tree(store)
    for card in _cards(client):
        for link in re.findall(r'href="(/results/watch/[0-9a-f]{64}/outcome\?choice=[a-z_]+)"', card):
            get(client, link)
    assert tree(store) == before


def _post_from_link(client, link: str, value: str, reason: str | None) -> str:  # noqa: ANN001
    html = get(client, link)
    token_name, token = re.search(r'name="([^"]+)" value="([^"]+)">\n<input type="hidden" name="submission_key"', html).groups()
    key = re.search(r'name="submission_key" value="([0-9a-f]+)"', html).group(1)
    data = {token_name: token, "submission_key": key, "outcome": value} | ({"written_reason": reason} if reason else {})
    return client.post(link.split("?")[0], data=data).get_data(as_text=True)


def test_final_outcome_not_overwritten_from_alert_action_only_corrected(env) -> None:  # noqa: ANN001
    client, _, store = env
    card = _cards(client)[0]
    link = re.search(r'href="(/results/watch/[0-9a-f]{64}/outcome)\?choice=', card).group(1)
    assert "Saved: 1 record" in _post_from_link(client, f"{link}?choice=concern_supported", "concern_supported", "Synthetic reason.")
    saved = sorted(p.read_bytes() for p in (store / "outcomes").glob("*.json"))
    page = _post_from_link(client, f"{link}?choice=concern_not_supported", "concern_not_supported", "Another synthetic reason.")
    assert "Not everything was saved" in page
    assert sorted(p.read_bytes() for p in (store / "outcomes").glob("*.json")) == saved  # nothing overwritten or added


# ---------------------------------------------------------------- wording approval and exclusions


def test_proposed_text_hidden_and_approved_text_rendered(tmp_path: Path) -> None:
    proposed = Catalogue(tuple(replace(e, status="blocked") for e in ENTRIES))  # every entry proposed: nothing may show
    client, _, _ = _app(tmp_path, proposed)
    for url in ("/", "/autopsy", "/watch", "/watch/timeline"):
        html = get(client, url)
        for entry in ENTRIES:
            if entry.status == "blocked" and len(entry.text) > 20 and "{" not in entry.text:
                assert entry.text not in html, (url, entry.key)
        assert "section-nav" not in html and "product-card" not in html
    approved = Catalogue(tuple(replace(e, status="approved") for e in ENTRIES))
    client, _, _ = _app(tmp_path, approved)
    html = get(client, "/")
    assert "Two tools for reviewing annotation quality and work patterns. Use either tool on its own, or both together." in html
    assert html.count('class="product-card"') == 2
    client, _, _ = _app(tmp_path, RESULTS_CATALOGUE)  # the released catalogue shows the approved new line
    assert "Use either tool on its own, or both together." in get(client, "/")
    pending = Catalogue(tuple(replace(e, status="blocked") if e.key == "results.home.line" else e for e in ENTRIES))
    client, _, _ = _app(tmp_path, pending)  # an unapproved line falls back to the older approved one
    assert "Two tools in one app. Choose where to start." in get(client, "/")


def test_no_video_watch_signal_is_shown(env) -> None:  # noqa: ANN001
    client, _, _ = env
    for url in ("/", "/watch", "/results/watch", "/watch/timeline", "/autopsy"):
        assert "video" not in get(client, url).lower(), url
