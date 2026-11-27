"""The records of the local model and the checks before a local run (Requirement 13, criteria 4 to 6).

Two committed files, both written by the owner and only read here (no server, no log, no network):

* ``data/model_answers/local_model_approved.json``: the approved model (tag, digest, parameter size, quantisation and
  documented context length). Gate M3 lists it for the local provider, so a change after approval stops a live run.
* ``data/model_answers/local_model.json``: the daily session record (date, server log line, listening address and
  what ``ollama`` showed for the model that day).

A local live run is refused when any of these holds: a file is missing or invalid; the session was not recorded today;
the log text lacks ``Ollama cloud disabled: true``; the address is not ``127.0.0.1:11434``; the approved record has no
tag, digest or context length; the recorded tag or digest differs from the approved file; ``--model-id`` differs from
the approved tag; the ``num_ctx`` of the plan is above the approved context length or differs from the session record.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError

LOCAL_MODEL_PATH: Final[str] = "data/model_answers/local_model.json"
LOCAL_APPROVED_PATH: Final[str] = "data/model_answers/local_model_approved.json"
FILE_VERSION: Final[str] = "1"
CLOUD_DISABLED_LINE: Final[str] = "Ollama cloud disabled: true"
LISTENING_ADDRESS: Final[str] = "127.0.0.1:11434"

_ADDRESS = re.compile(r"(?<![\d.])127\.0\.0\.1:11434(?!\d)")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class _Doc(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ApprovedModel(_Doc):
    """``local_model_approved.json``: the model the owner approved."""

    version: str = FILE_VERSION
    model_tag: str = ""
    digest: str = ""
    parameter_size: str = ""
    quantisation: str = ""
    documented_context_tokens: int | None = None


class Session(_Doc):
    """What the owner saw before this run: the date, the server log line and the listening address."""

    recorded_on: str = ""
    cloud_disabled_log_line: str = ""
    listening_address: str = ""


class ModelLicence(_Doc):
    name: str = ""
    source: str = ""
    checked_on: str = ""


class LocalModelRecord(_Doc):
    """``local_model.json``: the daily session record. Every value is filled by the owner."""

    version: str = FILE_VERSION
    session: Session = Session()
    model_tag: str = ""
    digest: str = ""
    parameter_size: str = ""
    quantisation: str = ""
    ollama_version: str = ""
    num_ctx: int | None = None
    processor_allocation: str = ""
    hardware: str = ""
    licence: ModelLicence = ModelLicence()


class LocalModelRefused(Exception):
    """A local run may not start. ``reasons`` lists every cause. The run script exits with 3."""

    def __init__(self, reasons: list[str]) -> None:
        self.reasons = list(reasons)
        super().__init__("local run refused: " + "; ".join(self.reasons))


def template() -> LocalModelRecord:
    """The committed template: the model tag and the hardware named by the spec, every other value empty."""
    return LocalModelRecord(
        model_tag="llama3.2:3b",
        hardware="16 GB RAM, Intel UHD integrated graphics, CPU inference",
        licence=ModelLicence(name="Llama 3.2 Community License and its Acceptable Use Policy"),
    )


def approved_template() -> ApprovedModel:
    return ApprovedModel(model_tag="llama3.2:3b")


def template_text(record: BaseModel) -> str:
    """Canonical file text: two-space indent, final newline, no byte-order mark."""
    return record.model_dump_json(indent=2) + "\n"


def load_local_model(path: Path) -> LocalModelRecord:
    return LocalModelRecord.model_validate_json(path.read_text(encoding="utf-8"))


def load_approved_model(path: Path) -> ApprovedModel:
    return ApprovedModel.model_validate_json(path.read_text(encoding="utf-8"))


def _session_reasons(session: Session, today: str) -> list[str]:
    reasons: list[str] = []
    if not _DATE.fullmatch(session.recorded_on):
        reasons.append("the session has no date")
    elif session.recorded_on != today:
        reasons.append(f"the session was recorded on {session.recorded_on}, not today ({today})")
    if CLOUD_DISABLED_LINE not in session.cloud_disabled_log_line:
        reasons.append(f"the server log line {CLOUD_DISABLED_LINE!r} is not recorded")
    if not _ADDRESS.search(session.listening_address):
        reasons.append(f"the listening address {LISTENING_ADDRESS} is not recorded")
    return reasons


def _approved_complete(approved: ApprovedModel) -> bool:
    return bool(approved.model_tag.strip() and approved.digest.strip() and approved.documented_context_tokens)


def _model_reasons(record: LocalModelRecord, approved: ApprovedModel, model_id: str) -> list[str]:
    if not _approved_complete(approved):
        return ["the approved model record has no tag, no digest or no documented context length"]
    reasons: list[str] = []
    if model_id != approved.model_tag:
        reasons.append("the model tag of the run differs from the approved model record")
    if record.model_tag != approved.model_tag:
        reasons.append("the recorded model tag differs from the approved model record")
    if record.digest != approved.digest:
        reasons.append("the recorded model digest differs from the approved model record")
    return reasons


def _read(root: Path) -> tuple[LocalModelRecord, ApprovedModel] | list[str]:
    """Both records, or the reasons that one of them is missing or invalid."""
    reasons: list[str] = []
    record = approved = None
    if not (root / LOCAL_MODEL_PATH).is_file():
        reasons.append("local_model.json is missing")
    if not (root / LOCAL_APPROVED_PATH).is_file():
        reasons.append("local_model_approved.json is missing")
    if reasons:
        return reasons
    try:
        record = load_local_model(root / LOCAL_MODEL_PATH)
    except (ValidationError, ValueError, OSError):
        reasons.append("local_model.json cannot be read")
    try:
        approved = load_approved_model(root / LOCAL_APPROVED_PATH)
    except (ValidationError, ValueError, OSError):
        reasons.append("local_model_approved.json cannot be read")
    return reasons if record is None or approved is None else (record, approved)


def local_model_reasons(root: Path, model_id: str, today: str) -> list[str]:
    """Every reason a local run of ``model_id`` may not start on the date ``today``. Empty means allowed."""
    found = _read(root)
    if isinstance(found, list):
        return found
    record, approved = found
    return _session_reasons(record.session, today) + _model_reasons(record, approved, model_id)


def num_ctx_reasons(root: Path, num_ctx: int | None) -> list[str]:
    """Reasons the ``num_ctx`` of the plan is not allowed: above the approved context length or not the recorded one."""
    found = _read(root)
    if isinstance(found, list):
        return found
    record, approved = found
    if num_ctx is None:
        return ["the plan has no num_ctx"]
    reasons: list[str] = []
    limit = approved.documented_context_tokens
    if limit is None or num_ctx > limit:
        reasons.append(f"num_ctx {num_ctx} is above the documented context length of the approved model")
    if record.num_ctx != num_ctx:
        reasons.append(f"num_ctx {num_ctx} of the plan differs from the num_ctx of the session record")
    return reasons


def require_local_model(root: Path, model_id: str, today: str, num_ctx: int | None = None) -> None:
    """Raise ``LocalModelRefused`` unless the session, the model and (given ``num_ctx``) the context size are allowed."""
    reasons = local_model_reasons(root, model_id, today)
    if not reasons and num_ctx is not None:
        reasons = num_ctx_reasons(root, num_ctx)
    if reasons:
        raise LocalModelRefused(reasons)
