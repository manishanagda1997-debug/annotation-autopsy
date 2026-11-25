"""Every kind of rendered page, with the data that produced it, for the wording and escaping checks.

A corpus entry holds the page HTML and the data values that may legitimately appear on it: string and
number values of the dossier, the import result and the decision files, and the problem messages, rule
codes and paths that the validator produced for that page's own input.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from annotation_autopsy.app.web import create_app
from annotation_autopsy.app.web.config import REPO_ROOT, demo_config
from annotation_autopsy.app.web.forms import TOKEN_FIELD
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes
from annotation_autopsy.report.validation_common import Issue
from tests.support.decision_tools import BytesProvider, place
from tests.support.journey_tools import BUNDLE, OPENED_DIRECTLY, sample_case
from tests.support.web_tools import html, imported, make_app

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "dossiers"
IMPORT_NAMES = ("demo", "no-sidecar", "ambiguous-join", "guideline-version-missing", "demographic-column-rejected")


@dataclass
class Page:
    name: str
    html: str
    data: set[str] = field(default_factory=set)


def values_of(obj: Any, found: set[str] | None = None) -> set[str]:
    found = set() if found is None else found
    if isinstance(obj, dict):
        for value in obj.values():
            values_of(value, found)
    elif isinstance(obj, list):
        for value in obj:
            values_of(value, found)
    elif isinstance(obj, bool) or obj is None:
        pass
    else:
        found.add(str(obj))
    return found


def issue_values(issues: tuple[Issue, ...]) -> set[str]:
    found: set[str] = set()
    for issue in issues:
        found |= {issue.message, issue.code, "/".join(str(p) for p in issue.path), issue.plain_path}
        prefix = f"{issue.plain_path}: "
        if issue.message.startswith(prefix):
            found.add(issue.message[len(prefix) :])
    return found


def folder_values(folder: Path) -> set[str]:
    found: set[str] = set()
    for path in sorted(folder.glob("*.decision.json")) if folder.is_dir() else []:
        data = path.read_bytes()
        found.add(path.name)
        try:
            found |= values_of(json.loads(data))
        except ValueError:
            pass
        found |= issue_values(validate_decision_bytes(data).issues)
    return found


def bundle_values() -> set[str]:
    found: set[str] = set()
    for path in sorted((BUNDLE / "import").glob("*.import.json")):
        found |= values_of(json.loads(path.read_text(encoding="utf-8")))
    return found


def build_corpus(root: Path) -> list[Page]:
    pages: list[Page] = []
    common = bundle_values()

    # import and select screens for every bundled import result
    for name in IMPORT_NAMES:
        client = make_app(root / f"import-{name}", name).test_client()
        imported(client)
        pages.append(Page(f"import:{name}", html(client.get("/import")), set(common)))
        pages.append(Page(f"select:{name}", html(client.get("/select")), set(common)))

    # every dossier, with decision files placed where the samples pair them
    decisions = root / "decisions"
    place(decisions, "D01", "D02", "D03", "D04", "D05", "D08", "D11", "D12", "D15", "D15M")
    for sample in sorted(p.stem.split(".")[0] for p in (BUNDLE / "dossiers").glob("*.dossier.json")):
        client = make_app(decisions, OPENED_DIRECTLY.get(sample, "demo")).test_client()
        value = imported(client)
        case = sample_case(sample)
        data = (BUNDLE / "dossiers" / f"{sample}.dossier.json").read_bytes()
        extra = values_of(json.loads(data)) | issue_values(validate_dossier_bytes(data).issues) | folder_values(decisions) | common
        pages.append(Page(f"dossier:{sample}", html(client.get(f"/dossier/{case}")), extra))
        if sample == "S01":
            form_page = html(client.get(f"/dossier/{case}/decision"))
            pages.append(Page("decision-form:S01", form_page, extra))
            sha = re.search(r'name="dossier_sha256" value="([0-9a-f]{64})"', form_page).group(1)
            form = {TOKEN_FIELD: value, "dossier_sha256": sha, "decision": "need_more_information", "role": "reviewer", "rationale": ""}
            pages.append(Page("decision-confirm:S01", html(client.post(f"/dossier/{case}/decision/confirm", data=form)), extra))
            pages.append(Page("error:E7", html(client.post(f"/dossier/{case}/decision/record", data={**form, "dossier_sha256": "0" * 64})), extra))
            pages.append(Page("error:provider", html(client.get("/dossier/DEMO-T-777/DEMO-A-777")), extra | {"No dossier is available for this submission."}))
            pages.append(Page("error:http", html(client.get("/no-such-page")), set()))

    # refused dossiers: every invalid fixture
    config = demo_config(REPO_ROOT, decisions_dir=root / "refused")
    for path in sorted((FIXTURES / "invalid").glob("*.dossier.json")):
        data = path.read_bytes()
        app = create_app(type(config)(importer=config.importer, provider=BytesProvider({("DEMO-T-001", "DEMO-A-001"): data}), decisions_dir=root / "refused", guideline_lookup=None))
        client = app.test_client()
        imported(client)
        pages.append(Page(f"error:{path.stem}", html(client.get("/dossier/DEMO-T-001/DEMO-A-001")), issue_values(validate_dossier_bytes(data).issues)))
    return pages
