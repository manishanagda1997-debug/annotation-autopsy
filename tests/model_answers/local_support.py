"""Constructed helpers for the local-provider tests (Requirement 13). No key, no network, no real model, no real data.

``build_local_root`` starts from the synthetic run root of ``run_support`` and adds what a local run needs: the plan
Settings with ``num_ctx``, a zero price record, the four local-only dataset records, ``local_model.json`` for today
and every approval file with the hashes of those files. The model digest here is invented.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

from annotation_autopsy.model_answers import gates
from annotation_autopsy.model_answers import provider_terms as pt
from annotation_autopsy.model_answers.local_model import LOCAL_APPROVED_PATH, LOCAL_MODEL_PATH
from annotation_autopsy.model_answers.providers.base import HttpResponse
from annotation_autopsy.model_answers.providers.fake import FakeTransport
from annotation_autopsy.model_answers.providers.ollama_rest import OllamaAdapter
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry
from tests.model_answers import run_support as rs
from tests.model_answers.provider_support import SETTINGS

PROVIDER = "ollama_local"
MODEL = "llama3.2:3b"
DIGEST = "sha256:0000000000000000000000000000000000000000000000000000000000000001"
NUM_CTX = 8192
DOCUMENTED_CONTEXT = 131072
TASK = "emotion_labels"
DATASET = "goemotions"
RUN_ID = f"{PROVIDER}-{DATASET}-{TASK}-001"
RECORDS = f"data/processed/model_runs/{RUN_ID}/run_records.jsonl"
TODAY = "2026-11-27"
LOG_LINE = 'time=2026-11-27T09:00:00.000+05:30 level=INFO source=routes.go msg="Ollama cloud disabled: true"'
BASIS = "Section 52(1)(a)(i) of the Indian Copyright Act, 1957, with the public CC BY 4.0 release by the authors."


class KeyTripwire(Mapping[str, str]):
    """An environment that fails the test on any access, so a read of the environment cannot go unseen."""

    def __getitem__(self, key: str) -> str:
        raise AssertionError("the local provider must not read the environment")

    def __iter__(self) -> Iterator[str]:
        raise AssertionError("the local provider must not read the environment")

    def __len__(self) -> int:
        raise AssertionError("the local provider must not read the environment")

    def get(self, key: str, default: Any = None) -> Any:
        raise AssertionError("the local provider must not read the environment")

    def __contains__(self, key: object) -> bool:
        raise AssertionError("the local provider must not read the environment")


def local_registry() -> ProviderRegistry:
    """The real local adapter. It never sends: the transport of every test is a ``FakeTransport``."""
    return ProviderRegistry({PROVIDER: OllamaAdapter()})


def chat_response(
    answer: Mapping[str, Any] | str,
    *,
    prompt_eval_count: int | None = 120,
    eval_count: int | None = 30,
    total_duration: int | None = 2_500_000_000,
    done: bool = True,
) -> HttpResponse:
    """A constructed ``/api/chat`` body with ``stream`` false."""
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    body: dict[str, Any] = {
        "model": MODEL,
        "created_at": "2026-11-27T04:00:00Z",
        "message": {"role": "assistant", "content": text},
        "done": done,
        "done_reason": "stop",
    }
    for name, value in (("total_duration", total_duration), ("prompt_eval_count", prompt_eval_count), ("eval_count", eval_count)):
        if value is not None:
            body[name] = value
    return HttpResponse(200, (("content-type", "application/json; charset=utf-8"),), json.dumps(body).encode("utf-8"))


def local_finding(value: str = "yes", evidence: str = "constructed text for a test") -> dict[str, str]:
    return {"value": value, "evidence": evidence, "source": rs.URL, "checked_on": rs.DAY}


def local_use_record(dataset_id: str, decision: str = "approved") -> dict[str, Any]:
    """One local-only record that satisfies R3.9. ``decision`` may be ``approved``, ``refused`` or empty."""
    statements = {name: local_finding() for name in pt.LOCAL_FINDINGS}
    statements["dataset_text_note"] = local_finding("as described by the authors", "the authors' own description of the released text")
    return {
        "dataset_id": dataset_id,
        "provider": PROVIDER,
        "licence_applies": local_finding(),
        "text_publicly_released": local_finding(),
        "paid_tier_excludes_training": local_finding(),
        "provider_terms_reviewed": local_finding(),
        "unresolved_rights": {"issues": ["rights of the original posters"], "material": "yes", "evidence": "not addressed by the licence", "source": rs.URL, "checked_on": rs.DAY},
        "legal_basis": local_finding("fair dealing for private use and research", BASIS),
        "decision": decision,
        "decided_on": rs.DAY if decision else "",
        "local_processing": statements,
    }


def write_local_use(root: Path, *, replace: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] | None = None) -> None:
    """Rewrite ``dataset_use.json``: the twelve external records and the four local ones. ``replace`` edits the local list."""
    path = root / pt.DATASET_USE_PATH
    document = json.loads(path.read_text(encoding="utf-8"))
    local = [local_use_record(d) for d in pt.DATASET_IDS]
    document["records"] = [r for r in document["records"] if r["provider"] != PROVIDER] + (replace(local) if replace else local)
    rs.write_json(path, document)


def local_model_document(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "version": "1",
        "session": {"recorded_on": TODAY, "cloud_disabled_log_line": LOG_LINE, "listening_address": "127.0.0.1:11434"},
        "model_tag": MODEL,
        "digest": DIGEST,
        "parameter_size": "3.2B",
        "quantisation": "Q4_K_M",
        "ollama_version": "0.0.0-test",
        "num_ctx": NUM_CTX,
        "processor_allocation": "100% CPU",
        "hardware": "16 GB RAM, Intel UHD integrated graphics, CPU inference",
        "licence": {"name": "Llama 3.2 Community License and its Acceptable Use Policy", "source": rs.URL, "checked_on": rs.DAY},
    }
    return {**document, **changes}


def write_local_model(root: Path, **changes: Any) -> None:
    rs.write_json(root / LOCAL_MODEL_PATH, local_model_document(**changes))


def approved_document(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "version": "1", "model_tag": MODEL, "digest": DIGEST, "parameter_size": "3.2B", "quantisation": "Q4_K_M",
        "documented_context_tokens": DOCUMENTED_CONTEXT,
    }
    return {**document, **changes}


def write_approved(root: Path, **changes: Any) -> None:
    rs.write_json(root / LOCAL_APPROVED_PATH, approved_document(**changes))


def approve_m3(root: Path) -> None:
    """Gate M3 as the local provider needs it: the plan, the prices and the approved model file."""
    listed = gates.required_artefacts("M3", DATASET, TASK, PROVIDER)
    document = {"gate": "M3", "approved_on": rs.DAY, "artefact_sha256": {rel: rs.sha256(root / rel) for rel in listed}}
    rs.write_json(root / gates.APPROVALS_DIR / "M3.json", document)


def build_local_root(tmp_path: Path, *, num_ctx: int | None = NUM_CTX, price: float = 0.0) -> Path:
    """A complete synthetic root for a local run of the emotion task. Every gate file is current."""
    root = rs.build_run_root(tmp_path, TASK, approved=False)
    settings = {**SETTINGS, **({} if num_ctx is None else {"num_ctx": num_ctx})}
    plan = rs.plan_document()
    plan["settings"][PROVIDER] = {t: dict(settings) for t in rs.DATASET}
    rs.write_json(root / gates.PLAN_PATH, plan)
    prices = rs.price_document()
    prices["prices"].append(
        {
            "provider": PROVIDER, "model_id": MODEL, "input_usd_per_million_tokens": price, "output_usd_per_million_tokens": price,
            "context_window_tokens": NUM_CTX, "source_url": "https://example.invalid/local-model", "checked_on": rs.DAY,
        }
    )
    rs.write_json(root / gates.PRICES_PATH, prices)
    write_local_use(root)
    write_local_model(root, num_ctx=NUM_CTX if num_ctx is None else num_ctx)
    write_approved(root)
    rs.approve_all(root, DATASET, TASK)
    approve_m3(root)
    return root


def run_local(
    root: Path,
    transport: FakeTransport | None,
    *extra: str,
    environ: Mapping[str, str] | None = None,
    model: str = MODEL,
    dataset: str = DATASET,
) -> int:
    """The run script for the local provider with an environment that fails on any access."""
    import run_model_answers

    return run_model_answers.main(
        ["--provider", PROVIDER, "--dataset-id", dataset, "--model-id", model, "--root", str(root), *extra],
        registry=local_registry(),
        transport=transport,
        environ=KeyTripwire() if environ is None else environ,
        licence_check=rs.licence_ok,
        clock=rs.Clock(),
        sleep=rs.Sleeper(),
        now=rs.fixed_now,
    )
