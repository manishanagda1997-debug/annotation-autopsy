"""App tests run with outbound network connections blocked (task 9.1).

Any attempt to open a network connection raises ``NetworkBlocked``. The Flask test client does not use
sockets, so the app's own pages are unaffected; a test that tried to reach the network would fail.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator

import pytest


class NetworkBlocked(RuntimeError):
    """A test tried to open a network connection."""


def _refuse(*args: object, **kwargs: object) -> None:
    raise NetworkBlocked(f"network access is blocked in app tests: {args[1:] if len(args) > 1 else args}")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(socket.socket, "connect", _refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", _refuse)
    monkeypatch.setattr(socket, "create_connection", _refuse)
    yield
