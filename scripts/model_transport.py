"""The only network module of Stage 4: ``send(request) -> response`` over ``urllib.request`` (R10.2, R10.3, R10.9).

Library code receives ``send`` as an injected ``Transport``. Nothing here reads the environment, a file or a
key: the key arrives inside the request headers, which this module never prints, logs or stores.

Rules, each covered by ``tests/model_answers/test_transport_script.py`` with the call site replaced:

- Only ``https`` URLs. The default HTTPS handler is built without a context, so the default context verifies
  the certificate and the host name.
- The opener holds exactly five handlers: HTTPS, ``ProxyHandler``, a redirect handler that follows nothing,
  ``HTTPDefaultErrorHandler`` and ``HTTPErrorProcessor``. A redirect is therefore never followed, to the same
  host or to another host, and no header is ever copied to a new target.
- One socket timeout per connection step and per read, taken as the larger of the connect and read timeouts
  of the Settings (``urllib`` offers no separate connect timeout).
- At most ``max_response_bytes`` bytes of a body are kept. A larger body, or a larger announced
  ``content-length``, is an ``oversize`` failure and no part of it is returned.
- An HTTP error status is a response, not an exception: the adapter classifies it. A timeout, a failed
  connection or an oversize body is a ``TransportFailure`` whose text holds a class name and no URL, header or key.
- ``_open`` is the single call that opens a connection. It has no branching and is exercised only by the live
  Capability_Check. The module imports no ``ssl``, ``socket`` or ``http.client``.
"""

from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

_SRC = str(Path(__file__).resolve().parents[1] / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)
from annotation_autopsy.model_answers.providers.base import HttpRequest, HttpResponse, TransportFailure  # noqa: E402

__all__ = ["HTTPError", "URLError", "build_opener", "send"]

HTTPS_PREFIX = "https://"
# Re-exported so that the tests can raise the two errors without importing urllib themselves.
HTTPError = urllib.error.HTTPError
URLError = urllib.error.URLError


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect, so the request headers can never reach another target."""

    def redirect_request(  # type: ignore[override]
        self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> urllib.request.Request | None:
        return None


def build_opener(*, https_handler: urllib.request.BaseHandler | None = None) -> urllib.request.OpenerDirector:
    """An opener with exactly five handlers. ``https_handler`` exists for tests."""
    opener = urllib.request.OpenerDirector()
    handlers = (
        https_handler if https_handler is not None else urllib.request.HTTPSHandler(),
        urllib.request.ProxyHandler(),
        _NoRedirect(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    )
    for handler in handlers:
        opener.add_handler(handler)
    return opener


def _open(request: urllib.request.Request, timeout: float) -> Any:
    """The one call that opens a connection (no branching)."""
    return build_opener().open(request, timeout=timeout)


def _failure_for(reason: object) -> TransportFailure:
    kind = "timeout" if isinstance(reason, TimeoutError) else "network"
    return TransportFailure(kind, f"transport failure: {type(reason).__name__}")


def _announced_size(response: Any) -> int | None:
    value = response.headers.get("content-length")
    return int(value) if isinstance(value, str) and value.strip().isdigit() else None


def _read(response: Any, status: int, limit: int) -> HttpResponse:
    """Read at most ``limit`` bytes of the body and close the response."""
    try:
        announced = _announced_size(response)
        if announced is not None and announced > limit:
            raise TransportFailure("oversize", f"the response announces more than {limit} bytes")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise TransportFailure("oversize", f"the response is larger than {limit} bytes")
    except OSError as error:
        raise _failure_for(error) from None
    finally:
        response.close()
    headers = tuple((str(name).lower(), str(value)) for name, value in response.headers.items())
    return HttpResponse(status, headers, bytes(data))


def send(request: HttpRequest) -> HttpResponse:
    """Send one request and return the response. Never follows a redirect, never retries, never logs."""
    if not request.url.startswith(HTTPS_PREFIX):
        raise ValueError("only https URLs are allowed")
    prepared = urllib.request.Request(request.url, data=request.body, headers=dict(request.headers), method=request.method)
    timeout = max(request.connect_timeout_s, request.read_timeout_s)
    try:
        response = _open(prepared, timeout)
    except HTTPError as error:
        return _read(error, error.code, request.max_response_bytes)
    except URLError as error:
        raise _failure_for(error.reason) from None
    except OSError as error:
        raise _failure_for(error) from None
    return _read(response, int(response.status), request.max_response_bytes)
