"""Skip ``study_dataset("<id>")`` tests when ``data/raw/<id>/`` is missing.

Also guards every test under ``tests/study/`` against real network use (R15.2).
"""

from __future__ import annotations

import socket
from collections.abc import Callable
from typing import Any

import pytest

from tests.support.real_data import RAW_DIR
from tests.support.study_skip import item_skip_reason

NETWORK_GUARD_MESSAGE = "real network use in a test"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        reason = item_skip_reason(item, RAW_DIR)
        if reason is not None:
            item.add_marker(pytest.mark.skip(reason=reason))


def _refuse(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError(NETWORK_GUARD_MESSAGE)


GUARDED_SOCKET_ATTRIBUTES: tuple[tuple[Any, str], ...] = (
    (socket.socket, "connect"),
    (socket.socket, "connect_ex"),
    (socket, "create_connection"),
    (socket, "getaddrinfo"),
    (socket, "gethostbyname"),
)


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Any]:
    """Make every connection or name lookup in a study test raise ``AssertionError``."""
    for owner, name in GUARDED_SOCKET_ATTRIBUTES:
        monkeypatch.setattr(owner, name, _refuse)
    return _refuse
