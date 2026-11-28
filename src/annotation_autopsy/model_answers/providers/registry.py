"""The registry of providers: the only place that names the concrete adapters.

The run engine works through the ``Provider`` protocol and a ``ProviderRegistry`` and never names a
provider. A further provider is added here, with its adapter module, and the run engine stays unchanged.
Tests build a registry that maps a provider name to a ``FakeProvider``.
"""

from __future__ import annotations

from collections.abc import Mapping

from annotation_autopsy.model_answers.providers.anthropic_rest import AnthropicAdapter
from annotation_autopsy.model_answers.providers.base import Provider
from annotation_autopsy.model_answers.providers.google_rest import GoogleAdapter
from annotation_autopsy.model_answers.providers.groq_rest import GroqAdapter
from annotation_autopsy.model_answers.providers.ollama_rest import OllamaAdapter
from annotation_autopsy.model_answers.providers.openai_rest import OpenAIAdapter


class UnknownProvider(KeyError):
    """A provider name has no adapter in the registry."""


class ProviderRegistry:
    """A read-only map from a provider name to its adapter."""

    def __init__(self, providers: Mapping[str, Provider]) -> None:
        self._providers: dict[str, Provider] = dict(providers)

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._providers))

    def get(self, name: str) -> Provider:
        try:
            return self._providers[name]
        except KeyError:
            raise UnknownProvider(name) from None

    def with_provider(self, name: str, provider: Provider) -> ProviderRegistry:
        """A new registry that also holds ``provider`` under ``name``."""
        return ProviderRegistry({**self._providers, name: provider})


def default_registry() -> ProviderRegistry:
    """The four external adapters and the local adapter, each under the name it reports."""
    adapters: tuple[Provider, ...] = (AnthropicAdapter(), GoogleAdapter(), GroqAdapter(), OllamaAdapter(), OpenAIAdapter())
    return ProviderRegistry({adapter.name: adapter for adapter in adapters})
