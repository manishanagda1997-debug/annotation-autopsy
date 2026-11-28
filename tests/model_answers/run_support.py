"""A synthetic repository root for the run-script tests. Everything here is constructed.

``build_run_root`` copies the committed configuration that the run script reads (Allowlists, templates, schemas,
the question and mapping files, ``providers.json`` and the field mappings), writes the synthetic tables of
``canary_fixture`` (fictional text, canary values in every other column), and writes a plan, a price file, the
manifests, the provider terms, the dataset-use records and every approval file with the hashes of those files.
No real data, no key, no network.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from annotation_autopsy.model_answers import gates
from annotation_autopsy.model_answers import provider_terms as pt
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.providers.fake import FakeProvider, FakeTransport, success_response
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry
from tests.model_answers.canary_fixture import build_canary_root
from tests.model_answers.provider_support import CANARY_KEY, SETTINGS, VALID_ANSWERS

DAY = "2026-11-27"
URL = "https://example.invalid/terms"
MODEL = "model-under-test"
PROVIDER = "openai"
DATASET = {"emotion_labels": "goemotions", "pair_judgement": "privacyalign", "safety_rating": "dices350", "survey_answers": "measuring_hate_speech"}
CASES = {"goemotions": ["k1", "k2"], "privacyalign": ["t1", "t2"], "dices350": ["c1", "c2"], "measuring_hate_speech": ["k1", "k2"]}
COPIED: tuple[str, ...] = (
    "data/model_answers/allowlists",
    "data/model_answers/capability/items.json",  # the items only: the committed run summaries stay out of test roots
    "data/model_answers/prompts",
    "data/model_answers/schemas",
    "data/model_answers/providers.json",
    "data/model_answers/measuring_hate_speech_mapping.json",
    "data/study_datasets/goemotions/field_mapping.md",
    "data/study_datasets/measuring_hate_speech/field_mapping.md",
    "data/study_datasets/privacyalign/field_mapping.md",
    "data/demo_guideline/dices_field_mapping.md",
)
EMOTION_ANSWER = VALID_ANSWERS["emotion_labels"]
PAIR_ANSWER = VALID_ANSWERS["pair_judgement"]


def key_variable() -> str:
    """The environment variable name of the provider under test, read from the committed providers file."""
    document = json.loads((REPO_ROOT / "data/model_answers/providers.json").read_text(encoding="utf-8"))
    return next(e["key_env"] for e in document["providers"] if e["provider"] == PROVIDER)


def environ(value: str = CANARY_KEY) -> dict[str, str]:
    return {key_variable(): value}


def registry() -> ProviderRegistry:
    """The fake provider under the name of a real provider, so the combination checks see a known name."""
    return ProviderRegistry({PROVIDER: FakeProvider()})


def licence_ok(*_: object) -> None:
    return None


def write_json(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copy_config(root: Path) -> None:
    for rel in COPIED:
        source, target = REPO_ROOT / rel, root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            shutil.copy2(source, target)


def plan_document(**changes: Any) -> dict[str, Any]:
    settings = {p: {t: dict(SETTINGS) for t in DATASET} for p in ("anthropic", "google", "openai")}
    document: dict[str, Any] = {
        "plan_version": "p-test", "seed": 1, "max_cases_per_task_type": 100, "hard_cap_usd": 10.0, "planned_budget_usd": 8.0,
        "contingency_reserve_usd": 2.0, "max_retries_per_run": 5, "max_consecutive_errors": 3, "backoff_seconds": [1.0, 2.0],
        "retry_after_cap_seconds": 30.0, "settings": settings,
        "pacing": {"google": {"requests_per_minute": 1000, "tokens_per_minute": 10_000_000}},
    }
    return {**document, **changes}


def price_document(input_price: float = 1.0, output_price: float = 4.0) -> dict[str, Any]:
    record = {
        "provider": PROVIDER, "model_id": MODEL, "input_usd_per_million_tokens": input_price, "output_usd_per_million_tokens": output_price,
        "context_window_tokens": 100_000, "source_url": "https://example.invalid/prices", "checked_on": DAY,
    }
    return {"prices": [record]}


def _finding(value: str = "yes") -> dict[str, str]:
    return {"value": value, "evidence": "text of the terms", "source": URL, "checked_on": DAY}


def _terms(provider: str) -> dict[str, Any]:
    return {
        "provider": provider, "decision": "approved", "decided_on": DAY, "access_tier": _finding("paid"),
        "tier_terms": _finding("terms of the tier"), "model_training_use": _finding("no"), "product_improvement_use": _finding("no"),
        "retention": _finding("30 days"),
        "abuse_monitoring": _finding("yes"), "human_review": _finding("limited"), "deletion": _finding("on request"),
    }


def _use(dataset_id: str, provider: str, decision: str = "approved") -> dict[str, Any]:
    return {
        "dataset_id": dataset_id, "provider": provider, "licence_applies": _finding(), "text_publicly_released": _finding(),
        "terms_exclude_data_use": _finding(), "provider_terms_reviewed": _finding(),
        "unresolved_rights": {"issues": [], "material": "no", "evidence": "none found", "source": URL, "checked_on": DAY},
        "legal_basis": {"value": "", "evidence": "", "source": "", "checked_on": ""}, "decision": decision, "decided_on": DAY,
    }


def write_terms(root: Path, *, refuse: tuple[str, str] | None = None) -> None:
    write_json(root / pt.TERMS_PATH, {"version": "1", "providers": [_terms(p) for p in pt.PROVIDERS]})
    records = [_use(d, p, "refused" if (d, p) == refuse else "approved") for d, p in pt.COMBINATIONS]
    write_json(root / pt.DATASET_USE_PATH, {"version": "1", "records": records})


def write_manifest(root: Path, dataset_id: str, task_type: str) -> None:
    keys = CASES[dataset_id]
    manifest: dict[str, Any] = {"manifest_version": "m1", "dataset_id": dataset_id, "task_type": task_type, "case_keys": keys}
    if task_type == "pair_judgement":
        manifest["presented_order"] = {keys[0]: "swapped", keys[1]: "original"}
    write_json(root / gates.manifest_path(dataset_id, task_type), manifest)


def approve(root: Path, gate: str, dataset_id: str, task_type: str) -> None:
    """Write ``approvals/<gate>.json`` with the hashes of the artefacts the gate must list."""
    listed = gates.required_artefacts(gate, dataset_id, task_type) or (gates.PLAN_PATH,)
    document = {"gate": gate, "approved_on": DAY, "artefact_sha256": {rel: sha256(root / rel) for rel in listed}}
    write_json(root / gates.APPROVALS_DIR / f"{gate}.json", document)


def approve_all(root: Path, dataset_id: str, task_type: str) -> None:
    for gate in gates.LIVE_GATES:
        approve(root, gate, dataset_id, task_type)


def build_run_root(tmp_path: Path, task_type: str = "emotion_labels", *, approved: bool = True) -> Path:
    """A complete synthetic root for one Task_Type. With ``approved=False`` no approval file is written."""
    root = tmp_path / "repo"
    _copy_config(root)
    build_canary_root(root)
    write_json(root / gates.PLAN_PATH, plan_document())
    write_json(root / gates.PRICES_PATH, price_document())
    write_terms(root)
    for task, dataset in DATASET.items():
        write_manifest(root, dataset, task)
    if approved:
        approve_all(root, DATASET[task_type], task_type)
    return root


def answer_responses(count: int, answer: dict[str, Any] | None = None, **kwargs: Any) -> list[Any]:
    return [success_response(answer or EMOTION_ANSWER, **kwargs) for _ in range(count)]


def fake_transport(*steps: Any) -> FakeTransport:
    return FakeTransport(steps)


class Clock:
    """A fake monotonic clock that advances 0.25 seconds on every reading."""

    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        self.value += 0.25
        return self.value


class Sleeper:
    def __init__(self) -> None:
        self.waits: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


def fixed_now() -> str:
    return "2026-11-27T10:00:00.000000Z"


def run_args(task_type: str, root: Path, *extra: str, model: str = MODEL) -> list[str]:
    return ["--provider", PROVIDER, "--dataset-id", DATASET[task_type], "--model-id", model, "--root", str(root), *extra]


def run_script(
    root: Path,
    task_type: str,
    transport: FakeTransport | None,
    *extra: str,
    env: dict[str, str] | None = None,
    licence: Callable[..., object] | None = licence_ok,
    sleeper: Sleeper | None = None,
    model: str = MODEL,
) -> int:
    import run_model_answers

    return run_model_answers.main(
        run_args(task_type, root, *extra, model=model),
        registry=registry(),
        transport=transport,
        environ=environ() if env is None else env,
        licence_check=licence,
        clock=Clock(),
        sleep=sleeper or Sleeper(),
        now=fixed_now,
    )
