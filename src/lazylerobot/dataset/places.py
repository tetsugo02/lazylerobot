"""Look around in the folders of a computer, to find a dataset."""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

from lazylerobot.dataset.reader import INFO, Dataset


@dataclass(frozen=True)
class Folder:
    name: str
    is_dataset: bool


class Place(Protocol):
    """A computer with folders. All paths are absolute. Each call can take long."""

    name: str
    """How ssh knows it; empty for the computer on which the program runs."""

    def home(self) -> PurePosixPath: ...

    def here(self) -> PurePosixPath:
        """Where to begin to look around."""
        ...

    def folders(self, path: PurePosixPath) -> list[Folder]:
        """The folders in a folder, by name. Raises OSError when it cannot be read."""
        ...

    def find(self, path: PurePosixPath) -> Folder | None:
        """The folder at a path, if there is one."""
        ...

    def open(self, path: PurePosixPath) -> Dataset: ...


class ThisComputer:
    name = ""

    def home(self) -> PurePosixPath:
        return PurePosixPath(Path.home())

    def here(self) -> PurePosixPath:
        """Where the program was started. A shell also knows by which links it got there."""
        shown = os.environ.get("PWD", "")
        try:
            if os.path.isabs(shown) and os.path.samefile(shown, os.curdir):
                return PurePosixPath(shown)
            return PurePosixPath(os.getcwd())
        except OSError:  # it has been removed
            return self.home()

    def folders(self, path: PurePosixPath) -> list[Folder]:
        with os.scandir(path) as entries:
            names = [entry.name for entry in entries if _leads_to_folder(entry)]
        return [
            Folder(name, _is_dataset(path / name))
            for name in sorted(names, key=lambda name: (name.lower(), name))
        ]

    def find(self, path: PurePosixPath) -> Folder | None:
        return Folder(path.name, _is_dataset(path)) if os.path.isdir(path) else None

    def open(self, path: PurePosixPath) -> Dataset:
        return Dataset.open(Path(path))


def resolve(path: str, here: PurePosixPath, home: PurePosixPath) -> PurePosixPath:
    """Where a path leads. As in a shell, ``..`` leads back out of a link by which one came."""
    full = home / path[2:] if path == "~" or path.startswith("~/") else here / path
    return PurePosixPath("/" + posixpath.normpath(full).lstrip("/"))


def _leads_to_folder(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir()
    except OSError:  # a link to where one may not look
        return False


def _is_dataset(path: PurePosixPath) -> bool:
    return os.path.isfile(path / INFO)
