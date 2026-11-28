"""The registry of providers and the provider neutrality of the run engine (task 8.4)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.providers.fake import FakeProvider
from annotation_autopsy.model_answers.providers.registry import ProviderRegistry, UnknownProvider, default_registry

PROVIDER_WORDS = re.compile(r"openai|anthropic|google|gemini|claude|chatgpt", re.IGNORECASE)
ENGINE_FILES = (
    "src/annotation_autopsy/model_answers/runner.py",
    "src/annotation_autopsy/model_answers/records.py",
    "src/annotation_autopsy/model_answers/cache.py",
    "src/annotation_autopsy/model_answers/gates.py",
    "src/annotation_autopsy/model_answers/run_summary.py",
    "scripts/run_model_answers.py",
)


def test_the_default_registry_holds_the_five_adapters_under_their_names() -> None:
    registry = default_registry()
    assert registry.names == ("anthropic", "google", "groq", "ollama_local", "openai")
    assert [registry.get(n).name for n in registry.names] == ["anthropic", "google", "groq", "ollama_local", "openai"]


def test_an_unknown_provider_is_refused() -> None:
    with pytest.raises(UnknownProvider):
        default_registry().get("nobody")


def test_a_further_provider_is_added_to_the_registry_alone() -> None:
    extended = default_registry().with_provider("further", FakeProvider())
    assert extended.names == ("anthropic", "further", "google", "groq", "ollama_local", "openai")
    assert default_registry().names == ("anthropic", "google", "groq", "ollama_local", "openai")  # the original is unchanged
    assert isinstance(extended.get("further"), FakeProvider)


def test_the_registry_copies_its_input() -> None:
    source = {"a": FakeProvider()}
    registry = ProviderRegistry(source)
    source["b"] = FakeProvider()
    assert registry.names == ("a",)


@pytest.mark.parametrize("rel", ENGINE_FILES)
def test_the_run_engine_and_the_script_name_no_provider(rel: str) -> None:
    text = (REPO_ROOT / rel).read_text(encoding="utf-8")
    assert PROVIDER_WORDS.findall(text) == [], rel


def test_only_the_registry_module_imports_the_concrete_adapters() -> None:
    adapters = ("openai_rest", "google_rest", "anthropic_rest", "ollama_rest")
    importers = sorted(
        p.relative_to(REPO_ROOT).as_posix()
        for folder in ("src", "scripts")
        for p in (REPO_ROOT / folder).rglob("*.py")
        if any(a in line for line in p.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith(("from ", "import ")) for a in adapters)
    )
    assert importers == ["src/annotation_autopsy/model_answers/providers/registry.py"]


def test_the_engine_modules_import_no_network_module_and_read_no_environment() -> None:
    for rel in ENGINE_FILES:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "urllib" not in text and "socket" not in text, rel
        if rel != "scripts/run_model_answers.py":
            assert "os.environ" not in text and "getenv" not in text, rel
    script = Path(REPO_ROOT / "scripts/run_model_answers.py").read_text(encoding="utf-8")
    assert script.count("os.environ") == 1  # the one default of ``main``; tests pass their own mapping
