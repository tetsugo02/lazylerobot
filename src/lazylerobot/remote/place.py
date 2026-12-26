"""The folders and datasets of another computer."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from lazylerobot.dataset.places import Folder
from lazylerobot.dataset.reader import EPISODES_DIR, INFO, Dataset
from lazylerobot.plugins import labels_of
from lazylerobot.remote.files import Files, RemotePath
from lazylerobot.remote.sftp import Attributes, ConnectionLost, Pending
from lazylerobot.remote.ssh import Connection


class OtherComputer:
    def __init__(self, connection: Connection) -> None:
        self.name = connection.host
        self.files = Files(connection)
        self._sftp = connection.sftp
        self._home = PurePosixPath(self._sftp.real(".").result())

    def home(self) -> PurePosixPath:
        return self._home

    def here(self) -> PurePosixPath:
        return self._home

    def folders(self, path: PurePosixPath) -> list[Folder]:
        found = self._sftp.folder(str(path))
        names = [name for name, a in found.items() if a.is_folder or a.is_link]
        # Everything is asked at once: it takes as long as asking for one of them.
        leads_to = {name: self._sftp.stat(f"{path}/{name}") for name in names}
        inside = {name: self._sftp.stat(f"{path}/{name}/{INFO}") for name in names}
        return [
            Folder(name, _is_file(inside[name]))
            for name in sorted(names, key=lambda name: (name.lower(), name))
            if _is_folder(leads_to[name])
        ]

    def find(self, path: PurePosixPath) -> Folder | None:
        there, inside = self._sftp.stat(str(path)), self._sftp.stat(f"{path}/{INFO}")
        return Folder(path.name, _is_file(inside)) if _is_folder(there) else None

    def open(self, path: PurePosixPath) -> Dataset:
        return open_dataset(RemotePath(path, files=self.files))


def open_dataset(path: Path) -> Dataset:
    """Open a dataset, wherever it is. If that is not here, it is read again, as it is now."""
    if not isinstance(path, RemotePath):
        return Dataset.open(path)
    root = path.resolve()
    root.files.forget(str(root))
    _warm(root)
    dataset = Dataset.open(root)
    # These are read on the screen, which must not wait for them there.
    labels_of(dataset.root), dataset.fingerprint()
    return dataset


def _warm(root: RemotePath) -> None:
    """What describes a dataset is in many small files. All of them are needed."""
    meta = root / "meta"
    try:
        found = root.files.source.folder(str(meta))
    except ConnectionLost:
        raise
    except OSError:
        return  # not a dataset: who opens it says so
    files = [str(meta / name) for name, a in found.items() if not (a.is_folder or a.is_link)]
    root.files.warm([*files, *map(str, (root / EPISODES_DIR).glob("*/*.parquet"))])


def _attributes(pending: Pending[Attributes]) -> Attributes | None:
    try:
        return pending.result()
    except ConnectionLost:
        raise
    except OSError:
        return None


def _is_folder(pending: Pending[Attributes]) -> bool:
    found = _attributes(pending)
    return found is not None and found.is_folder


def _is_file(pending: Pending[Attributes]) -> bool:
    found = _attributes(pending)
    return found is not None and not found.is_folder
