"""Configuration of the web app. Paths come from here; app code holds no absolute path (requirement 24.2)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.app.import_result import Importer
from annotation_autopsy.app.live.config import LiveConfig
from annotation_autopsy.app.messages import CATALOGUE, LIVE_CATALOGUE, Catalogue
from annotation_autopsy.app.provider import DossierProvider, SampleProvider
from annotation_autopsy.app.results.config import ResultsConfig
from annotation_autopsy.app.results.messages import RESULTS_CATALOGUE
from annotation_autopsy.app.sample_importer import SampleImporter
from annotation_autopsy.app.service import GuidelineLookup, file_guideline_lookup

REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_BUNDLE = Path("data") / "demo_samples"
DEFAULT_DECISIONS = Path("data") / "processed" / "decisions"
DEFAULT_GUIDELINES = {"1.0": Path("data") / "demo_guideline" / "demo_safety_guideline_v1.md"}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class AppConfig:
    importer: Importer
    provider: DossierProvider
    decisions_dir: Path
    guideline_lookup: GuidelineLookup | None
    catalogue: Catalogue = CATALOGUE
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    results: ResultsConfig | None = None
    results_catalogue: Catalogue = RESULTS_CATALOGUE
    live: LiveConfig | None = None
    live_catalogue: Catalogue = LIVE_CATALOGUE


def demo_config(root: Path = REPO_ROOT, *, decisions_dir: Path | None = None, import_name: str = "demo",
                protected_store: Path | None = None) -> AppConfig:
    """The demonstration set-up: the committed bundle, the fictional guideline and a decisions folder.

    ``protected_store`` is given only by ``run_app.py --demo`` (a temporary folder); otherwise recording stays off.
    """
    bundle = root / DEFAULT_BUNDLE
    return AppConfig(
        importer=SampleImporter(bundle / "import" / f"{import_name}.import.json"),
        provider=SampleProvider(bundle),
        decisions_dir=decisions_dir if decisions_dir is not None else root / DEFAULT_DECISIONS,
        guideline_lookup=file_guideline_lookup({version: root / rel for version, rel in DEFAULT_GUIDELINES.items()}),
        results=ResultsConfig(repo_root=root, protected_store=protected_store),
    )
