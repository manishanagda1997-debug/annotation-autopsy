"""Provider layer basics: request and response records, the protocols, the error classes and ``scrub``.

Everything here is pure. The one function that touches the network is ``send`` in
``scripts/model_transport.py``, and library code receives it as an injected ``Transport``.

A key value is never stored in a record. ``HttpRequest.headers`` is excluded from ``repr`` and from
every ``summary``, and every text that comes from a provider, a transport or an exception passes
through ``scrub`` before it is stored or printed (Requirement 3, criterion 7).
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Final, Literal, Protocol

from annotation_autopsy.model_answers.budget import estimate_tokens
from annotation_autopsy.model_answers.config import Settings

REMOVED: Final[str] = "[removed]"
DEFAULT_MAX_RESPONSE_BYTES: Final[int] = 1_000_000
SAFE_TEXT_LIMIT: Final[int] = 500
STRUCTURED_MODE: Final[str] = "json_schema"
PROVIDER_DEFAULT: Final[str] = "provider_default"
# The one plain-HTTP endpoint of the whole feature (Requirement 13, criteria 2 and 3). It is a constant. No
# environment variable, plan field or option changes it, and the transport accepts it by exact comparison.
LOCAL_ENDPOINT: Final[str] = "http://127.0.0.1:11434/api/chat"


class ErrorClass(StrEnum):
    """The error classes of Requirement 10, criterion 5."""

    AUTH = "auth"
    BAD_REQUEST = "bad_request"
    RATE_LIMIT = "rate_limit"
    SERVER = "server"
    TIMEOUT = "timeout"
    NETWORK = "network"
    REFUSAL = "refusal"
    MALFORMED = "malformed"
    OVERSIZE = "oversize"
    # The three limit stops (Requirement 10, criterion 15). Each stops the run at once and leaves the Case open for a
    # resume. ``quota``: a confirmed exhausted quota (daily, monthly, billing or credit). ``unclassified_429``: a 429
    # that documented fields cannot classify (fail closed). ``rate_limit_paused``: a confirmed per-minute limit whose
    # stated wait is above the cap of the plan, so the run pauses instead of retrying early.
    QUOTA = "quota"
    UNCLASSIFIED_429 = "unclassified_429"
    RATE_LIMIT_PAUSED = "rate_limit_paused"


RETRYABLE: Final[frozenset[ErrorClass]] = frozenset(
    {ErrorClass.TIMEOUT, ErrorClass.NETWORK, ErrorClass.RATE_LIMIT, ErrorClass.SERVER}
)
STOPS_PROVIDER: Final[frozenset[ErrorClass]] = frozenset({ErrorClass.AUTH, ErrorClass.BAD_REQUEST})
LIMIT_STOPS: Final[frozenset[ErrorClass]] = frozenset({ErrorClass.QUOTA, ErrorClass.UNCLASSIFIED_429, ErrorClass.RATE_LIMIT_PAUSED})


# ---------------------------------------------------------------- scrub


def _forms(secret: str) -> set[str]:
    """The secret as written, as JSON text and as URL-encoded text."""
    return {secret, json.dumps(secret)[1:-1], urllib.parse.quote(secret, safe=""), urllib.parse.quote_plus(secret)}


def scrub(text: str, secrets: Iterable[str]) -> str:
    """Remove every secret value, in each written form, from ``text``. An empty secret is ignored."""
    forms = sorted({form for secret in secrets if secret for form in _forms(secret) if form}, key=len, reverse=True)
    for form in forms:
        text = text.replace(form, REMOVED)
    return text


def scrub_object(value: Any, secrets: Iterable[str]) -> Any:
    """``scrub`` applied to every string (and every key) of a parsed JSON value."""
    held = tuple(secrets)
    if isinstance(value, str):
        return scrub(value, held)
    if isinstance(value, Mapping):
        return {scrub(str(k), held): scrub_object(v, held) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [scrub_object(v, held) for v in value]
    return value


def safe_text(text: str, secrets: Iterable[str], limit: int = SAFE_TEXT_LIMIT) -> str:
    """Scrub first, then cut to ``limit`` characters, so a cut can never leave half of a key behind."""
    cleaned = " ".join(scrub(text, secrets).split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "..."


# ---------------------------------------------------------------- keys


class KeyNotSet(Exception):
    """The environment variable of a provider is not set. The text names the variable, never a value."""

    def __init__(self, variable: str) -> None:
        self.variable = variable
        super().__init__(f"environment variable {variable} is not set")


def read_key(variable: str, environ: Mapping[str, str] | None = None) -> str:
    """Return the value of the environment variable ``variable`` (the name comes from ``providers.json``)."""
    source = os.environ if environ is None else environ
    value = source.get(variable, "")
    if not value.strip():
        raise KeyNotSet(variable)
    return value


# ---------------------------------------------------------------- records


Headers = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class HttpRequest:
    """One request for the transport. ``headers`` may hold a key, so it is never shown or stored."""

    url: str
    body: bytes
    headers: Headers = field(repr=False)
    connect_timeout_s: float
    read_timeout_s: float
    max_response_bytes: int
    method: str = "POST"

    def summary(self) -> dict[str, object]:
        """What may be stored: the URL, the method, the limits and the body size. No header, no key."""
        return {
            "url": self.url,
            "method": self.method,
            "body_bytes": len(self.body),
            "connect_timeout_s": self.connect_timeout_s,
            "read_timeout_s": self.read_timeout_s,
            "max_response_bytes": self.max_response_bytes,
        }


@dataclass(frozen=True)
class HttpResponse:
    """One response from the transport. Header names are lower case."""

    status: int
    headers: Headers
    body: bytes

    def header(self, name: str) -> str | None:
        wanted = name.lower()
        for key, value in self.headers:
            if key.lower() == wanted:
                return value
        return None


class TransportFailure(Exception):
    """The transport got no complete response. ``kind`` is ``timeout``, ``network`` or ``oversize``."""

    KINDS: ClassVar[tuple[str, ...]] = ("timeout", "network", "oversize")

    def __init__(self, kind: str, safe_message: str = "") -> None:
        if kind not in self.KINDS:
            raise ValueError(f"unknown transport failure kind: {kind}")
        self.kind = kind
        self.safe_message = safe_message or kind
        super().__init__(self.safe_message)


class ProviderError(Exception):
    """A failed attempt with its class. ``safe_message`` holds no key and no raw provider text beyond a cut."""

    def __init__(
        self,
        error_class: ErrorClass,
        safe_message: str,
        *,
        http_status: int | None = None,
        retry_after_s: float | None = None,
        no_retry_hint: bool = False,
        request_sent: bool = True,
        request_id: str | None = None,
    ) -> None:
        self.error_class = error_class
        self.safe_message = safe_message
        self.http_status = http_status
        self.retry_after_s = retry_after_s
        self.no_retry_hint = no_retry_hint
        self.request_sent = request_sent
        self.request_id = request_id
        super().__init__(f"{error_class.value}: {safe_message}")


def local_error(message: str) -> ProviderError:
    """A failure before the request left the machine: the only case that may cost zero (design, retry policy)."""
    return ProviderError(ErrorClass.BAD_REQUEST, message, request_sent=False)


def malformed(message: str, *, http_status: int | None = None) -> ProviderError:
    return ProviderError(ErrorClass.MALFORMED, message, http_status=http_status)


@dataclass(frozen=True)
class CallSpec:
    """Everything an adapter needs for one request. The model ID is decided at gate M3 and is only passed in."""

    task_type: str
    model_id: str
    system: str
    user: str
    schema: Mapping[str, Any]
    settings: Settings
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES


def estimated_request_tokens(call: CallSpec) -> int:
    """Conservative estimate of a whole request: system, user and schema text, plus the output limit of the Settings."""
    text = "\n".join((call.system, call.user, json.dumps(call.schema, ensure_ascii=False, sort_keys=True)))
    return estimate_tokens(text) + call.settings.max_output_tokens


@dataclass(frozen=True)
class BuiltRequest:
    """A request with the facts a Run_Record needs about how it was built."""

    http: HttpRequest
    api_version: str
    omitted_settings: tuple[str, ...] = ()
    schema_keywords_removed: tuple[str, ...] = ()


@dataclass(frozen=True)
class Usage:
    """Token counts as billed. ``output_tokens`` includes reasoning tokens. ``None`` is a Missing_Value."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None

    @property
    def missing(self) -> bool:
        """True when a count that the cost needs is absent (the record says ``usage_missing``)."""
        return self.input_tokens is None or self.output_tokens is None


@dataclass(frozen=True)
class ModelReply:
    """What a provider answered, in the fields every adapter fills. Nothing is inferred."""

    outcome: Literal["answered", "refused"]
    answer_text: str | None
    refusal_text: str | None
    returned_model_id: str | None
    provider_model_version: str | None
    request_id: str | None
    finish_reason: str | None
    usage: Usage
    processing_ms: int | None = None


@dataclass(frozen=True)
class ErrorHints:
    """What an adapter reads from an error response.

    ``quota_exhausted``: the error confirms an exhausted quota (daily, monthly, billing or credit).
    ``unclassified_429``: a 429 that documented fields cannot classify as a per-minute limit or an exhausted quota.
    ``retry_after_s``: a wait the provider states in the body, used when no ``Retry-After`` header is sent.
    ``model_output_failed``: the provider rejected the model's own output (for example a failed schema check), which
    is a model failure, not a fault of the request.
    """

    quota_exhausted: bool = False
    message: str | None = None
    retry_after_s: float | None = None
    model_output_failed: bool = False
    unclassified_429: bool = False


class Transport(Protocol):
    """The injected network function. It returns a response for any HTTP status and raises ``TransportFailure``."""

    def __call__(self, request: HttpRequest, /) -> HttpResponse: ...


class Provider(Protocol):
    """A pure adapter. It builds a request and reads a body. It never sends and never reads the environment."""

    name: str

    def build_request(self, call: CallSpec, api_key: str) -> BuiltRequest: ...

    def parse_body(self, body: Mapping[str, Any], headers: Headers) -> ModelReply: ...

    def error_hints(self, body: Mapping[str, Any] | None, headers: Headers = ()) -> ErrorHints: ...


# ---------------------------------------------------------------- shared helpers for adapters


def json_bytes(document: Mapping[str, Any]) -> bytes:
    """The request body as compact UTF-8 JSON."""
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def count_field(container: Mapping[str, Any] | None, name: str) -> int | None:
    """A token count, ``None`` when absent. A value that is not a non-negative whole number is malformed."""
    if container is None or name not in container or container[name] is None:
        return None
    value = container[name]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise malformed(f"usage field {name} is not a non-negative whole number")
    return value


def mapping_or_none(value: object, name: str) -> Mapping[str, Any] | None:
    """``None`` when ``value`` is absent, the mapping when it is one, malformed otherwise."""
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise malformed(f"{name} is not an object")
    return value


def text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def header_value(headers: Headers, name: str) -> str | None:
    """The value of a response header (names compared in lower case), ``None`` when absent or empty."""
    wanted = name.lower()
    for key, value in headers:
        if key.lower() == wanted:
            return value or None
    return None


def check_common_settings(call: CallSpec) -> None:
    """Refuse locally what no adapter implements: another structured-output mode."""
    if call.settings.structured_output_mode != STRUCTURED_MODE:
        raise local_error(f"structured_output_mode {call.settings.structured_output_mode!r} is not implemented")
    if not call.system.strip() or not call.user.strip():
        raise local_error("the system and the user text must not be empty")


_SAFE_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def check_model_id(model_id: str) -> str:
    """A model ID is passed through unchanged, and refused locally when it could alter a URL path."""
    if not _SAFE_MODEL_ID.fullmatch(model_id):
        raise local_error("the model ID has characters that are not allowed")
    return model_id


def reduce_schema(schema: Mapping[str, Any], allowed: frozenset[str]) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Copy ``schema`` keeping only the keywords in ``allowed``. Return the copy and the removed keyword names.

    Property names, enum values and ``required`` entries are data, not keywords, and are never filtered. The
    removed keywords are reported, because ``validate_answer`` stays the judge of every rule that a provider
    does not enforce.
    """
    removed: set[str] = set()

    def walk(node: Mapping[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key not in allowed:
                removed.add(key)
            elif key == "properties" and isinstance(value, Mapping):
                out[key] = {name: walk(sub) for name, sub in value.items()}
            elif key == "items" and isinstance(value, Mapping):
                out[key] = walk(value)
            elif key in ("anyOf", "allOf") and isinstance(value, list):
                out[key] = [walk(sub) for sub in value]
            else:
                out[key] = json.loads(json.dumps(value))
        return out

    return walk(schema), tuple(sorted(removed))

