"""app-results Requirement 13: the back link to the section card page, on every in-section page and nowhere else."""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.layout import SECTION_LANDING, back_link, section_of
from tests.support.web_tools import html, imported

S01 = "DEMO-T-001/DEMO-A-001"
TEXT = {"autopsy": "Back to Annotation Autopsy", "watch": "Back to AI and Behaviour Watch"}
TARGET = {"autopsy": "/autopsy", "watch": "/watch"}
AUTOPSY_PAGES = ("/import", "/select", f"/dossier/{S01}", f"/dossier/{S01}/decision", "/results/engine-dev", "/results/rubric",
                 "/results/heldout", "/autopsy/how-it-works")
WATCH_PAGES = ("/results/watch", "/watch/timeline", "/results/feedback", "/results/rule-review", "/watch/how-it-works",
               "/live/practice", "/watch/live")
NOT_PAGES = {"static", "results_pages.home", "live_pages.receive_live_event", "live_pages.receive_live_exchange",
             "live_pages.receive_live_list-update"}


def make(tmp: Path, *, catalogue=DEV_RESULTS_CATALOGUE, summary: bool = True):  # noqa: ANN001, ANN201
    config = demo_config(REPO_ROOT, decisions_dir=tmp / "decisions")
    results = replace(config.results, engine_dev_published_summary=summary)
    return create_app(replace(config, results=results, results_catalogue=catalogue))


def main_of(page: str) -> str:
    return page.split('<main id="main" tabindex="-1">', 1)[1]


def link(section: str) -> str:
    return f'<a href="{TARGET[section]}">{TEXT[section]}</a>'


@pytest.fixture()
def client(tmp_path: Path):  # noqa: ANN201
    c = make(tmp_path).test_client()
    imported(c)
    return c


@pytest.mark.parametrize("path", AUTOPSY_PAGES + ("/results/engine-dev/published",))
def test_back_link_on_every_annotation_autopsy_page(client, path: str) -> None:  # noqa: ANN001
    response = client.get(path)
    assert response.status_code == 200, path
    main = main_of(html(response))
    assert main.count(link("autopsy")) == 1 and "Back to AI and Behaviour Watch" not in main
    assert main.lstrip().startswith(f"<p>{link('autopsy')}</p>")  # the first thing in the main content


@pytest.mark.parametrize("path", WATCH_PAGES)
def test_back_link_on_every_watch_page(client, path: str) -> None:  # noqa: ANN001
    response = client.get(path)
    assert response.status_code == 200, path
    main = main_of(html(response))
    assert main.count(link("watch")) == 1 and "Back to Annotation Autopsy" not in main
    assert main.lstrip().startswith(f"<p>{link('watch')}</p>")


@pytest.mark.parametrize("path", ["/", "/autopsy", "/watch"])
def test_no_back_link_on_the_home_page_and_the_two_card_pages(client, path: str) -> None:  # noqa: ANN001
    response = client.get(path)
    assert response.status_code == 200
    assert "Back to " not in html(response)


def test_every_page_endpoint_is_in_a_section_and_has_the_right_back_link(tmp_path: Path) -> None:
    app = make(tmp_path)
    with app.test_request_context():
        for rule in app.url_map.iter_rules():
            if rule.endpoint in NOT_PAGES:
                continue
            section = section_of(rule.endpoint)
            assert section is not None, f"{rule.endpoint} has no section, so it would have no back link"
            found = back_link(DEV_RESULTS_CATALOGUE, rule.endpoint)
            if rule.endpoint == SECTION_LANDING[section]:
                assert found is None, rule.endpoint
            else:
                assert found is not None and found.label == TEXT[section] and found.href == TARGET[section], rule.endpoint


def test_the_link_is_left_out_while_its_wording_is_proposed(tmp_path: Path) -> None:
    from annotation_autopsy.app.results.messages import ENTRIES, Catalogue
    blocked = Catalogue(tuple(replace(e, status="blocked") if e.key.startswith("results.nav.back.") else e for e in ENTRIES))
    c = make(tmp_path, catalogue=blocked).test_client()
    imported(c)
    for path in ("/import", "/results/engine-dev", "/watch/timeline"):
        assert "Back to " not in html(c.get(path)), path


def test_the_link_is_a_plain_link_without_shortcut_or_backspace_handling(client) -> None:  # noqa: ANN001
    for path in ("/import", "/results/rubric", "/watch/timeline"):
        page = html(client.get(path))
        anchor = re.search(r"<a href=\"/(?:autopsy|watch)\">Back to [^<]+</a>", page)
        assert anchor is not None
        assert "tabindex" not in anchor.group(0) and "onclick" not in anchor.group(0) and "accesskey" not in page.lower()
        assert not re.search(r"onkey|keydown|keyup|keypress|backspace", page, re.I)
