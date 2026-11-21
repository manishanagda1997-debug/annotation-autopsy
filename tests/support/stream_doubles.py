"""Plain doubles for the downloader tests of task 5.11. No network library is imported.

``Stream`` is an iterator double that records ``close()``. ``Result`` is a fetch result whose
``iter()`` is a different object (so both must be closed). Exceptions are plain classes.
"""

from __future__ import annotations

import hashlib
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.study.download import PinEntry

BODY = b"id,label\n1,a\n2,b\n"
HOST = "example.org"
PATH_SECRET = "pathsecret42"
QUERY_SECRET = "querysecret42"
USER_SECRET = "usersecret42"
PASS_SECRET = "passsecret42"
FRAGMENT_SECRET = "fragsecret42"
MESSAGE_SECRET = "excsecret42"
SECRETS = (PATH_SECRET, QUERY_SECRET, USER_SECRET, PASS_SECRET, FRAGMENT_SECRET, MESSAGE_SECRET)
SECRET_URL = (
    f"https://{USER_SECRET}:{PASS_SECRET}@{HOST}/{PATH_SECRET}/file.csv?token={QUERY_SECRET}#{FRAGMENT_SECRET}"
)


class PlainError(Exception):
    """A plain exception class standing in for a foreign retrieval error."""


class SafeMessageError(Exception):
    """A plain exception with a ``safe_message`` attribute, like ``FetchError`` but without urllib."""

    def __init__(self, safe_message: str) -> None:
        super().__init__(safe_message)
        self.safe_message = safe_message


class Stream:
    """Iterator double. ``fail_after`` chunks it raises ``error``; ``close()`` is counted."""

    def __init__(
        self,
        chunks: list[Any] | None = None,
        *,
        error: BaseException | None = None,
        fail_after: int | None = None,
        close_raises: bool = False,
        final_host: object = None,
        redirect_count: object = None,
    ) -> None:
        self.chunks = [BODY] if chunks is None else chunks
        self.error = error
        self.fail_after = fail_after
        self.close_raises = close_raises
        self.final_host = final_host
        self.redirect_count = redirect_count
        self.index = 0
        self.closes = 0

    def __iter__(self) -> Stream:
        return self

    def __next__(self) -> Any:
        if self.error is not None and self.fail_after is not None and self.index >= self.fail_after:
            raise self.error
        if self.index >= len(self.chunks):
            raise StopIteration
        chunk = self.chunks[self.index]
        self.index += 1
        return chunk

    def close(self) -> None:
        self.closes += 1
        if self.close_raises:
            raise OSError(f"close failed {MESSAGE_SECRET}")


class Result:
    """A fetch result with its own ``close``; ``iter()`` returns the inner ``Stream``."""

    def __init__(self, inner: Stream, close_raises: bool = False) -> None:
        self.inner = inner
        self.close_raises = close_raises
        self.closes = 0

    def __iter__(self) -> Stream:
        return self.inner

    def close(self) -> None:
        self.closes += 1
        if self.close_raises:
            raise OSError(f"result close failed {MESSAGE_SECRET}")


class Fetcher:
    """A fetch callable that returns one prepared object and records the URLs it was asked for."""

    def __init__(self, result: object = None, *, call_error: BaseException | None = None) -> None:
        self.result = Stream() if result is None else result
        self.call_error = call_error
        self.calls: list[str] = []

    def __call__(self, url: str) -> Any:
        self.calls.append(url)
        if self.call_error is not None:
            raise self.call_error
        return self.result


def pin_entry(body: bytes = BODY, path: str = "data/a.csv", url: str = SECRET_URL, **changes: Any) -> PinEntry:
    values: dict[str, Any] = dict(
        path=path, url=url, size=len(body), sha256=hashlib.sha256(body).hexdigest(),
        sha256_label="computed_by_download", revision="c" * 40, pin_version="pin-v1",
    )
    values.update(changes)
    return PinEntry(**values)


def make_layout(tmp_path: Path) -> tuple[Path, Path]:
    anchor = tmp_path / "raw"
    root = anchor / "ds"
    anchor.mkdir()
    return anchor, root


def all_paths(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*")}


def error_texts(exc: BaseException) -> list[str]:
    """``str``, ``repr`` and the formatted traceback (with any chained exceptions) of ``exc``."""
    return [str(exc), repr(exc), "".join(traceback.format_exception(exc))]


def fixed_clock(moment: Any) -> Callable[[], Any]:
    return lambda: moment
