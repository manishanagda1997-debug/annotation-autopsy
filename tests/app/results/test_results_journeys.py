"""Stage 11 task 9: every results page in each state, offline, writing nothing (synthetic data only).

The app tests' conftest refuses every outbound socket, so each journey here also shows that no page reaches the network.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import DEV_RESULTS_CATALOGUE
from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import demo_config
from tests.app.results import test_engine_dev_page as engine_page
from tests.app.results import test_heldout_page as heldout_page
from tests.app.results import test_rubric_page as rubric_page
from tests.app.results import test_watch_page as watch_page


def _rubric(tmp: Path, state: str) -> dict:
    root = tmp / "repo"
    root.mkdir()
    if state != "pending":
        rubric_page.write(root, lock_ok=state == "loaded")
    return {"repo_root": root}


def _engine(tmp: Path, state: str) -> dict:
    if state == "pending":
        (tmp / "repo").mkdir()
        return {"repo_root": tmp / "repo"}
    root, records, outputs = engine_page.build(tmp, complete=state == "loaded")
    return {"repo_root": root, "engine_dev_record_folder": records, "engine_dev_output_folder": outputs}


def _heldout(tmp: Path, state: str) -> dict:
    if state == "pending":
        (tmp / "repo").mkdir()
        return {"repo_root": tmp / "repo", "engine_v1_commit": heldout_page.COMMIT}
    root, records = heldout_page.build(tmp, commit=heldout_page.COMMIT if state == "loaded" else "d" * 40)
    return {"repo_root": root, "heldout_record_folder": records, "engine_v1_commit": heldout_page.COMMIT}


def _watch(tmp: Path, state: str) -> dict:
    if state == "pending":
        (tmp / "repo").mkdir()
        return {"repo_root": tmp / "repo"}
    root = watch_page.repo(tmp)
    if state == "error":  # one changed byte breaks the manifest hash
        path = root / "results" / "watch_report" / "watch_report.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["limitations"]["statement"] += " "
        path.write_text(json.dumps(data), encoding="utf-8")
    return {"repo_root": root}


PAGES = {"/results/rubric": _rubric, "/results/engine-dev": _engine, "/results/heldout": _heldout, "/results/watch": _watch,
         "/watch/timeline": _watch}
STATES = ("pending", "error", "loaded")


def tree(*folders: Path | None) -> dict[str, tuple[int, int]]:
    return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for f in folders if f is not None and f.exists()
            for p in sorted(f.rglob("*"))}


def main_of(html: str) -> str:
    return html.split('<main id="main" tabindex="-1">', 1)[1].split("</main>", 1)[0]


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("url", sorted(PAGES))
def test_journey_each_results_page_pending_error_loaded(tmp_path: Path, url: str, state: str) -> None:
    fields = PAGES[url](tmp_path, state)
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results=ResultsConfig(**fields),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    client = create_app(config).test_client()
    before = tree(tmp_path)
    response = client.get(url)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    main = main_of(html)
    assert ('class="results-pending' in main) is (state == "pending"), (url, state)
    assert ('class="results-error' in main) is (state == "error"), (url, state)
    assert 'href="/"' in html  # every page links back to the home page
    assert tree(tmp_path) == before  # opening a page writes nothing anywhere


def test_opening_a_results_page_writes_nothing(tmp_path: Path) -> None:
    """Every results, section and form page, opened in turn against loaded sources and a store, changes no file."""
    root = watch_page.repo(tmp_path)
    rubric_page.write(root)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    store.chmod(0o700)
    config = replace(demo_config(decisions_dir=tmp_path / "decisions"), results=ResultsConfig(repo_root=root, protected_store=store),
                     results_catalogue=DEV_RESULTS_CATALOGUE)
    client = create_app(config).test_client()
    flag = client.get("/results/watch").get_data(as_text=True).split("/outcome?choice=")[0].rsplit("/results/watch/", 1)[1]
    urls = ("/", "/autopsy", "/watch", "/results/rubric", "/results/engine-dev", "/results/heldout", "/results/watch",
            "/watch/timeline", f"/results/watch/{flag}/outcome", f"/results/watch/{flag}/outcome?choice=inconclusive")
    before = tree(tmp_path)
    for url in urls:
        assert client.get(url).status_code == 200, url
    assert tree(tmp_path) == before
