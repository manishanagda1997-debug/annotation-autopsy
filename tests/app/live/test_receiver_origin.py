"""Property 9: only an exact Origin match is accepted.

Feature: live-activity-recorder, Property 9. **Validates: Requirements 8.7, 8.8**
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.app.live.receiver import PATHS, Request
from tests.app.live.receiver_helpers import ORIGIN, focus, make_rig

WRONG = st.one_of(
    st.none(), st.just(""), st.just(ORIGIN.upper()), st.just(ORIGIN + "/"), st.just(ORIGIN + " "),
    st.just(ORIGIN.replace("chrome-extension", "https")), st.just("http://127.0.0.1:5000"),
    st.just("chrome-extension://" + "z" * 32), st.just("null"), st.text(max_size=40),
).filter(lambda value: value != ORIGIN)


@settings(max_examples=60, deadline=None)
@given(WRONG, st.sampled_from(PATHS))
def test_any_other_origin_is_refused_before_the_body_is_read(origin: str | None, path: str) -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        before = rig.files()
        reads: list[int] = []

        def read_body() -> bytes:
            reads.append(1)
            return b"{}"

        response = rig.receiver.handle(Request("POST", path, origin, rig.token, 2, read_body))
        assert response.status == 403
        assert reads == []
        assert rig.files() == before
        assert not any(name.lower().startswith("access-control") for name in response.headers)


def test_exact_origin_is_accepted_and_body_is_read() -> None:
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        assert rig.post(focus()).status == 200


def test_body_is_not_parsed_when_origin_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    from annotation_autopsy.app.live import receiver as module

    def boom(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("the body was parsed")

    monkeypatch.setattr(module.json, "loads", boom)
    with tempfile.TemporaryDirectory() as directory:
        rig = make_rig(Path(directory))
        assert rig.post(focus(), origin="https://example.invalid").status == 403
