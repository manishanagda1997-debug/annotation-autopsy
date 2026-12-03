"""Configurations, their canonical hash and the `engine-v1` freeze helper (Requirement 7; task 3 part).

`data/engine/configurations.json` holds the named configurations `external` and `local`. The configuration hash is the
SHA-256 of the canonical JSON of the whole file (sorted keys, no spaces, UTF-8).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

CONFIGURATIONS_PATH = Path("data/engine/configurations.json")
ENGINE_PRICES_PATH = Path("data/engine/prices.json")
LOCAL_PROVIDER = "ollama_local"
FREEZE_TAG = "engine-v1"
CONFIGURATION_NAMES = ("external", "local")


class ConfigError(ValueError):
    """The Configurations file is missing or malformed, or a freeze check fails."""


class Configuration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    provider: Annotated[str, Field(min_length=1)]
    model_id: Annotated[str, Field(min_length=1)]
    prompt_version: Annotated[str, Field(min_length=1)]
    temperature: Annotated[float, Field(ge=0.0, le=2.0)] | None
    max_output_tokens: Annotated[int, Field(gt=0)]
    reasoning_setting: Annotated[str, Field(min_length=1)]
    bm25_top_k: Annotated[int, Field(ge=0, le=20)]
    judgement_attempt_limit: Literal[2]
    transport_attempt_limit: Annotated[int, Field(ge=1, le=5)]
    # The Ollama context size sent in every local request (Stage 4 Requirement 13.6); null for every other provider.
    num_ctx: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _num_ctx_only_local(self) -> "Configuration":
        if (self.provider == LOCAL_PROVIDER) != (self.num_ctx is not None):
            raise ValueError(f"num_ctx is required for {LOCAL_PROVIDER} and must be null for every other provider")
        return self


class ConfigurationsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    kind: Literal["engine_configurations"]
    schema_version: Literal[1]
    configurations: dict[Literal["external", "local"], Configuration]


def canonical_bytes(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def configuration_hash(raw: bytes) -> str:
    """The SHA-256 of the canonical JSON of a Configurations file given as bytes."""
    return hashlib.sha256(canonical_bytes(json.loads(raw.decode("utf-8")))).hexdigest()


@dataclass(frozen=True)
class LoadedConfigurations:
    file: ConfigurationsFile
    sha256: str

    def get(self, name: str) -> Configuration:
        if name not in self.file.configurations:
            raise ConfigError(f"no configuration named {name!r}")
        return self.file.configurations[name]  # type: ignore[index]


def parse_configurations(raw: bytes) -> LoadedConfigurations:
    try:
        parsed = ConfigurationsFile.model_validate_json(raw, strict=True)
    except ValidationError as error:
        raise ConfigError(f"{CONFIGURATIONS_PATH.as_posix()} is malformed ({error.error_count()} problems)") from None
    if set(parsed.configurations) != set(CONFIGURATION_NAMES):
        raise ConfigError("the Configurations must name exactly external and local")
    return LoadedConfigurations(parsed, configuration_hash(raw))


def load_configurations(root: Path) -> LoadedConfigurations:
    try:
        raw = (root / CONFIGURATIONS_PATH).read_bytes()
    except OSError:
        raise ConfigError(f"{CONFIGURATIONS_PATH.as_posix()} cannot be read") from None
    return parse_configurations(raw)


class GitState(Protocol):
    """Read-only facts about the repository that the freeze checks need."""

    def head_has_tag(self, tag: str) -> bool: ...
    def tree_is_clean(self) -> bool: ...
    def file_at_tag(self, tag: str, path: str) -> bytes | None: ...
    def tag_commit(self, tag: str) -> str | None: ...


@dataclass(frozen=True)
class LocalGit:
    """GitState from the local git command, read-only. It never changes the repository."""

    root: Path

    def _run(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, check=False, timeout=60)

    def head_has_tag(self, tag: str) -> bool:
        head, tagged = self._run("rev-parse", "HEAD"), self._run("rev-parse", f"{tag}^{{commit}}")
        return head.returncode == 0 and tagged.returncode == 0 and head.stdout.strip() == tagged.stdout.strip()

    def tree_is_clean(self) -> bool:
        status = self._run("status", "--porcelain", "--untracked-files=normal")
        return status.returncode == 0 and not status.stdout.strip()

    def file_at_tag(self, tag: str, path: str) -> bytes | None:
        shown = self._run("show", f"{tag}:{path}")
        return shown.stdout if shown.returncode == 0 else None

    def tag_commit(self, tag: str) -> str | None:
        tagged = self._run("rev-parse", f"{tag}^{{commit}}")
        return tagged.stdout.decode().strip() if tagged.returncode == 0 else None

    def head_commit(self) -> str | None:
        head = self._run("rev-parse", "HEAD")
        return head.stdout.decode().strip() if head.returncode == 0 else None


def freeze_problems(git: GitState, current_raw: bytes) -> list[str]:
    """The freeze checks of Requirement 12.3 that precede any held-out read, in order; empty when all pass."""
    if not git.head_has_tag(FREEZE_TAG):
        return [f"the current commit is not the {FREEZE_TAG} tag"]
    if not git.tree_is_clean():
        return ["the working tree is not clean"]
    frozen = git.file_at_tag(FREEZE_TAG, CONFIGURATIONS_PATH.as_posix())
    if frozen is None or configuration_hash(frozen) != configuration_hash(current_raw):
        return [f"the configuration hash differs from the one recorded at {FREEZE_TAG}"]
    return []
