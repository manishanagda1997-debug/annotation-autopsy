"""Receiver unit tests (live-activity-recorder task 6.4). Made-up data only; no network.

**Validates: Requirements 8.9 to 8.14, 15.8, 15.19**
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from annotation_autopsy.app.live import receiver as module
from annotation_autopsy.app.live.receiver import (
    MAX_BODY_BYTES, MAX_EVENTS_PER_MINUTE, PATH_EVENT, PATH_EXCHANGE, PATH_LIST_UPDATE, REFUSE_LIST, REFUSE_RATE,
    REFUSE_SIZE, Request,
)
from annotation_autopsy.app.live.session import REFUSE_EXCHANGE, REFUSE_MODE as SESSION_REFUSE_MODE, REFUSE_TOKEN
from tests.app.live.receiver_helpers import ORIGIN, SESSION_REF, SHA, focus, make_rig, paste, service


def padded(size: int) -> bytes:
    """A JSON object of exactly ``size`` bytes."""
    base = json.dumps({**paste(), "pad": ""}).encode()
    return json.dumps({**paste(), "pad": "x" * (size - len(base))}).encode()


def test_body_over_limit_refused_and_at_limit_read(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    over = padded(MAX_BODY_BYTES + 1)
    assert len(over) == MAX_BODY_BYTES + 1
    response = rig.post(None, raw=over)
    assert (response.status, response.body["message"]) == (413, REFUSE_SIZE)
    edge = padded(MAX_BODY_BYTES)
    assert len(edge) == MAX_BODY_BYTES
    response = rig.post(None, raw=edge)
    assert response.body["message"] != REFUSE_SIZE  # read and judged on content (unknown field), not on size


def test_declared_length_over_limit_is_refused_without_reading(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    reads: list[int] = []
    response = rig.receiver.handle(Request("POST", PATH_EVENT, ORIGIN, rig.token, MAX_BODY_BYTES + 1,
                                           lambda: reads.append(1) or b"{}"))
    assert response.status == 413 and reads == []


def test_the_121st_event_in_a_minute_is_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    for n in range(MAX_EVENTS_PER_MINUTE):
        assert rig.post(paste(f"e{n}")).status == 200
    response = rig.post(paste("e-extra"))
    assert (response.status, response.body["message"]) == (429, REFUSE_RATE)
    assert len(rig.store.read_events(SESSION_REF)) == MAX_EVENTS_PER_MINUTE
    rig.ticker.seconds = 61.0
    assert rig.post(paste("e-later")).status == 200


@pytest.mark.parametrize(("path", "method"), [
    ("/live/other", "POST"), ("/", "POST"), ("/live/event/", "POST"), (PATH_EVENT, "GET"), (PATH_EXCHANGE, "PUT"),
    (PATH_LIST_UPDATE, "DELETE"), (PATH_EVENT, "OPTIONS"),
])
def test_unknown_path_or_method_is_refused(tmp_path: Path, path: str, method: str) -> None:
    rig = make_rig(tmp_path)
    before = rig.files()
    response = rig.post(paste(), path=path, method=method)
    assert response.status in (404, 405)
    assert rig.files() == before


def test_refusals_never_echo_a_value(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    secret = "secret-marker-value-77"
    attempts = [
        rig.post({**paste(), secret: secret}),
        rig.post({**paste(), "character_count_before": secret}),
        rig.post(paste(), token=secret),
        rig.post(paste(), origin=secret),
        rig.post(None, raw=secret.encode()),
        rig.post({"kind": secret, "event_id": secret}),
        rig.post({"code": secret}, path=PATH_EXCHANGE),
        rig.post({"list_version": secret, "list_sha256": secret}, path=PATH_LIST_UPDATE),
        rig.post(paste(), path="/live/" + secret),
        rig.post(service(), ),
    ]
    for response in attempts:
        assert response.status >= 400
        assert secret not in json.dumps(response.body)
    assert attempts[-1].body["message"] == REFUSE_LIST


def test_no_cross_origin_permission_header(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    responses = [rig.post(paste()), rig.post(paste(), origin="https://example.invalid"),
                 rig.post(paste(), path="/nope"), rig.post(paste(), method="OPTIONS")]
    for response in responses:
        assert not any(name.lower().startswith("access-control") for name in response.headers)


def test_event_refused_after_the_session_is_stopped(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    assert rig.post(paste("before")).status == 200
    rig.sessions.stop(SESSION_REF)
    response = rig.post(paste("after"))
    assert (response.status, response.body["message"]) == (401, REFUSE_TOKEN)
    assert len(rig.store.read_events(SESSION_REF)) == 1


def test_event_for_a_mode_that_is_off_is_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, modes=("focus_mode",))
    rig.receiver.registry(SESSION_REF).register("v1", SHA)
    response = rig.post(service())
    assert (response.status, response.body["message"]) == (403, SESSION_REFUSE_MODE)
    assert rig.post(focus()).status == 200


def test_unknown_token_and_missing_token_refused(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    assert rig.post(paste(), token="wrong").body["message"] == REFUSE_TOKEN
    assert rig.post(paste(), token=None).body["message"] == REFUSE_TOKEN


def test_exchange_gives_a_token_once(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    code = rig.sessions.start("c" * 64, True)
    first = rig.post({"code": code.code}, path=PATH_EXCHANGE, token=None)
    assert first.status == 200 and first.body["session_ref"] == "c" * 64
    second = rig.post({"code": code.code}, path=PATH_EXCHANGE, token=None)
    assert (second.status, second.body["message"]) == (403, REFUSE_EXCHANGE)


def test_list_update_registers_the_pair_so_a_service_match_is_accepted(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    assert rig.post(service()).status == 409
    update = rig.post({"list_version": "v1", "list_sha256": SHA}, path=PATH_LIST_UPDATE)
    assert update.status == 200
    assert rig.post(service()).status == 200


def test_receiver_source_has_no_deletion_call() -> None:
    source = Path(module.__file__).read_text(encoding="utf-8")
    for needle in ("unlink", "rmtree", "os.remove", "delete_session", "rmdir"):
        assert needle not in source


def test_incomplete_interval_is_accepted_and_confirmed(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    response = rig.post(focus("open1", complete=False))
    assert response.status == 200 and response.body["complete"] is False
    stored = rig.store.read_events(SESSION_REF)[0]
    assert stored.last_confirmed_at == stored.observation.end
