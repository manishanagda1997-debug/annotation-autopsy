"""The explicit output folder of every writing script (design Mechanism 4; Req 3.4 to 3.7).

``OutputFolder.open`` takes only the parsed arguments. A missing folder is created only with
``--create-output-folder``. ``write`` takes a ``LayoutName`` (never a path), refuses an existing file unless
``--overwrite`` was given, refuses a link, anything that is not a regular file, and a name that resolves outside the
folder, and
writes atomically. ``append`` adds bytes to the end of a log and leaves every earlier byte as it was.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import FileLabel, MsgId
from annotation_autopsy.ingest.fileio import write_bytes_atomic


class OutputFolder:
    def __init__(self, folder: Path, overwrite: bool) -> None:
        self.folder = folder
        self.overwrite = overwrite

    @classmethod
    def open(cls, args: argparse.Namespace) -> "OutputFolder":
        folder = getattr(args, "output_folder", None)
        if not isinstance(folder, Path):
            raise BenchmarkError(MsgId.OUTPUT_FOLDER_MISSING)
        if not folder.exists():
            if not getattr(args, "create_output_folder", False):
                raise BenchmarkError(MsgId.OUTPUT_FOLDER_NOT_FOUND)
            folder.mkdir(parents=True)
        if not folder.is_dir():
            raise BenchmarkError(MsgId.OUTPUT_FOLDER_NOT_FOUND)
        return cls(folder, bool(getattr(args, "overwrite", False)))

    def path_of(self, name: LayoutName) -> Path:
        if not isinstance(name, LayoutName):
            raise TypeError("write takes a LayoutName")
        return self.folder / name

    def check_writable(self, name: LayoutName) -> FileLabel:
        """Every refusal ``write`` would make, without writing; a caller runs it before it prints anything."""
        target = self.path_of(name)
        label = FileLabel(str(name))
        if target.is_symlink() or (target.exists() and (not target.is_file() or target.resolve().parent != self.folder.resolve())):
            raise BenchmarkError(MsgId.FILE_EXISTS, file=label)
        if target.exists() and not self.overwrite:
            raise BenchmarkError(MsgId.FILE_EXISTS, file=label)
        return label

    def write(self, name: LayoutName, data: bytes) -> FileLabel:
        label = self.check_writable(name)
        write_bytes_atomic(self.path_of(name), data)
        return label

    def append(self, name: LayoutName, data: bytes) -> FileLabel:
        """Add ``data`` after the existing bytes of an append-only log (``--overwrite`` plays no part)."""
        target = self.path_of(name)
        label = FileLabel(str(name))
        if target.is_symlink() or (target.exists() and target.resolve().parent != self.folder.resolve()):
            raise BenchmarkError(MsgId.FILE_EXISTS, file=label)
        before = target.read_bytes() if target.exists() else b""
        write_bytes_atomic(target, before + data)
        return label
