"""Files on another computer. They are read in parts, and each part only once.

What has arrived is kept in memory and never written to a disk. A dataset can be opened with
a ``RemotePath`` as with any other path.
"""

from __future__ import annotations

import contextlib
import io
import os
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from lazylerobot.remote.sftp import Attributes, Pending
from lazylerobot.remote.ssh import Connection

BLOCK = 32768
"""Bytes that are asked for at a time. Every server sends at least this many."""

MOST = 256 << 20
"""Bytes that are kept. Those that have not been used for longest go first."""

MOST_OPEN = 64
"""Files that are open at a time on the other computer."""

QUEUE = 0.1
"""Seconds of data that may be under way for what is fetched ahead. Whatever is needed at once
has to wait for that long."""


@dataclass(frozen=True)
class Part:
    """Some blocks of a file, the last one included."""

    path: str
    first: int
    last: int


class Files:
    """Safe to use from several threads."""

    def __init__(self, connection: Connection, most: int = MOST) -> None:
        self.connection = connection
        self.sftp, self.host = connection.sftp, connection.host
        self._most = most
        self._lock = threading.RLock()
        self._attributes: dict[str, Pending[Attributes]] = {}
        self._handles: OrderedDict[str, Pending[bytes]] = OrderedDict()
        self._blocks: OrderedDict[tuple[str, int], Pending[bytes]] = OrderedDict()
        self._ahead: list[tuple[str, int]] = []
        """What is still to be fetched, the last one first."""
        self._find: Callable[[], Sequence[Part]] | None = None
        self._turn = 0
        """Counts how often it was said what to fetch."""
        self._more = threading.Condition(self._lock)
        self._fetcher: threading.Thread | None = None

    # --- one file

    def attributes(self, path: str) -> Pending[Attributes]:
        with self._lock:
            if path not in self._attributes:
                self._attributes[path] = self.sftp.stat(path)
            return self._attributes[path]

    def prepare(self, path: str) -> None:
        """Open a file that will be read."""
        self._handle(path)

    def _handle(self, path: str) -> Pending[bytes]:
        with self._lock:
            if path not in self._handles:
                self._handles[path] = self.sftp.open(path)
                if len(self._handles) > MOST_OPEN:
                    # What has been asked with it is answered first: they keep their order.
                    self._release(self._handles.popitem(last=False)[1])
            self._handles.move_to_end(path)
            return self._handles[path]

    def _release(self, pending: Pending[bytes]) -> None:
        with contextlib.suppress(OSError):  # it could not be opened: who wanted to read it knows
            self.sftp.release(pending.result())

    def ask(self, path: str, first: int, last: int) -> None:
        """Ask for some blocks, unless they are here or on their way."""
        size = self.attributes(path).result().size
        blocks = range(first, min(last, (size - 1) // BLOCK) + 1)
        with self._lock:
            missing = [i for i in blocks if (path, i) not in self._blocks]
        if not missing:
            return
        self._handle(path).result()  # wait for it while others can go on
        with self._lock:
            handle = self._handle(path).result()  # and see that it is still open
            for i in missing:
                if (path, i) not in self._blocks:
                    self._blocks[path, i] = self.sftp.read(handle, i * BLOCK, BLOCK)
            while len(self._blocks) * BLOCK > self._most:
                self._blocks.popitem(last=False)

    def block(self, path: str, i: int, ahead: int = 0) -> bytes:
        """One block; those after it are asked for as well, since they are often next."""
        self.ask(path, i, i + ahead)
        with self._lock:
            pending = self._blocks.get((path, i))
            if pending is None:  # it had to go at once: there is very little room
                handle = self._handle(path).result()
                pending = self.sftp.read(handle, i * BLOCK, BLOCK)
            else:
                self._blocks.move_to_end((path, i))
        data = pending.result()
        whole = min(BLOCK, self.attributes(path).result().size - i * BLOCK)
        while len(data) < whole:  # a server may send less than it was asked for
            handle = self._handle(path).result()
            rest = self.sftp.read(handle, i * BLOCK + len(data), whole - len(data)).result()
            if not rest:
                raise EOFError(f"{path} has become shorter")
            data += rest
        return data

    def forget(self, folder: str) -> None:
        """Read everything in a folder again the next time: it may have changed."""

        def inside(path: str) -> bool:
            return path == folder or path.startswith(f"{folder.rstrip('/')}/")

        with self._lock:
            self._attributes = {p: a for p, a in self._attributes.items() if not inside(p)}
            for key in [key for key in self._blocks if inside(key[0])]:
                del self._blocks[key]
            for path in [path for path in self._handles if inside(path)]:
                self._release(self._handles.pop(path))
            self._ahead = [key for key in self._ahead if not inside(key[0])]

    # --- many at a time

    def warm(self, paths: Sequence[str]) -> None:
        """Ask for whole files at once. Each alone would take several ways there and back."""
        for start in range(0, len(paths), MOST_OPEN):
            some = paths[start : start + MOST_OPEN]
            for path in some:
                self.attributes(path), self._handle(path)
            for path in some:
                self.ask(path, 0, self.attributes(path).result().size // BLOCK)

    def fetch(self, find: Callable[[], Sequence[Part]] | None) -> None:
        """Get some parts in the background, side by side, instead of what was to be fetched
        before. Finding out which ones may take long, too, so that is done there as well.
        Only a little is under way at a time: something else can be needed first."""
        with self._more:
            self._ahead, self._find = [], find
            self._turn += 1
            self._more.notify_all()
            if self._fetcher is None and find is not None:
                self._fetcher = threading.Thread(target=self._fetch, name="fetch", daemon=True)
                self._fetcher.start()

    def _plan(self) -> None:
        with self._lock:
            find, self._find, turn = self._find, None, self._turn
        if find is None:
            return
        order = [
            ((i - part.first + 1) / (part.last - part.first + 1), part.path, i)
            for part in find()
            for i in range(part.first, part.last + 1)
        ]
        with self._lock:
            if turn == self._turn:  # nobody has changed their mind in the meantime
                self._ahead = [(path, i) for _, path, i in sorted(order, reverse=True)]

    def _fetch(self) -> None:
        under_way: deque[tuple[Pending[bytes], float]] = deque()
        window, began, arrived, way = 4, time.monotonic(), 0, float("inf")
        try:
            while True:
                with self._more:
                    if not (self._ahead or self._find or under_way):
                        self._more.wait_for(lambda: self._ahead or self._find)
                        began, arrived = time.monotonic(), 0
                self._plan()
                with self._lock:
                    following = self._ahead.pop() if self._ahead else None
                    here = following in self._blocks
                if following is not None and not here:
                    path, i = following
                    self.ask(path, i, i)
                    with self._lock:
                        under_way.append((self._blocks[following], time.monotonic()))
                while under_way and (len(under_way) >= window or following is None):
                    pending, asked = under_way.popleft()
                    pending.result()
                    now, arrived = time.monotonic(), arrived + 1
                    # The shortest time is that of the way there and back. As many are under
                    # way as arrive in that time, and in QUEUE.
                    way = min(way, now - asked)
                    window = round(arrived / max(0.001, now - began) * (way + QUEUE))
                    window = max(4, min(256, window))
        except (OSError, EOFError, KeyError):  # whoever needs it next is told
            with self._lock:
                self._ahead, self._find, self._fetcher = [], None, None


class Reader(io.RawIOBase):
    """One place in a file. Several can read the same file."""

    def __init__(self, files: Files, path: str) -> None:
        self._files, self._path, self._at = files, path, 0
        size = files.attributes(path)
        files.prepare(path)  # it is on its way while the size is waited for
        self._size = size.result().size

    def readinto(self, buffer: Any) -> int:
        count = min(len(buffer), self._size - self._at)
        if count <= 0:
            return 0
        block = self._files.block(self._path, self._at // BLOCK, ahead=1)
        data = block[self._at % BLOCK :][:count]
        buffer[: len(data)] = data
        self._at += len(data)
        return len(data)

    def seek(self, offset: int, whence: int = os.SEEK_SET) -> int:
        self._at = offset + (0, self._at, self._size)[whence]
        return self._at

    def tell(self) -> int:
        return self._at

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True


@dataclass(frozen=True)
class Status:
    """As much of ``os.stat_result`` as is known."""

    st_size: int
    st_mtime_ns: int


if TYPE_CHECKING:
    # To the type checker it is a path like any other, so that all that reads datasets can
    # take it. What would write to it is not there, and what goes past pathlib raises.
    _Path = Path
else:
    _Path = PurePosixPath


class RemotePath(_Path):
    """A path on another computer, with what is needed to read a dataset."""

    def __init__(self, *segments: str | PurePosixPath, files: Files) -> None:
        super().__init__(*segments)
        self.files = files

    def with_segments(self, *segments: Any) -> RemotePath:
        return RemotePath(*segments, files=self.files)

    def __fspath__(self) -> str:
        # Without this, ``open(path)`` would open the file of that name on this computer.
        raise TypeError(f"{self.address} is on another computer")

    @property
    def address(self) -> str:
        return f"{self.files.host}:{self}"

    def _attributes(self) -> Attributes | None:
        try:
            return self.files.attributes(str(self)).result()
        except (FileNotFoundError, NotADirectoryError, PermissionError):
            return None

    def exists(self, *, follow_symlinks: bool = True) -> bool:
        return self._attributes() is not None

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        found = self._attributes()
        return found is not None and not found.is_folder

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        found = self._attributes()
        return found is not None and found.is_folder

    def stat(self, *, follow_symlinks: bool = True) -> Any:
        found = self.files.attributes(str(self)).result()
        return Status(found.size, found.changed * 1_000_000_000)

    def open(self, *_: Any, **__: Any) -> Any:
        return io.BufferedReader(Reader(self.files, str(self)), BLOCK)

    def read_bytes(self) -> bytes:
        with self.open() as file:
            data: bytes = file.read()
            return data

    def read_text(self, *_: Any, **__: Any) -> str:
        return self.read_bytes().decode()

    def resolve(self, strict: bool = False) -> RemotePath:
        return self.with_segments(self.files.sftp.real(str(self)).result())

    def iterdir(self) -> Generator[RemotePath, None, None]:
        for name in sorted(self.files.sftp.folder(str(self))):
            yield self / name

    def glob(self, pattern: str, **options: Any) -> Generator[RemotePath, None, None]:
        """Only with a pattern for each folder on the way, as in ``*/*.parquet``."""
        first, _, rest = pattern.partition("/")
        try:
            found = [path for path in self.iterdir() if fnmatchcase(path.name, first)]
        except OSError:  # as with other paths: what cannot be read has nothing in it
            return
        for path in found:
            if rest:
                yield from path.glob(rest)
            else:
                yield path


def readable(path: Path) -> Any:
    """What PyArrow and PyAV can read: a path, or an open file if it is not on this computer."""
    return path.open() if isinstance(path, RemotePath) else path


def address_of(path: Path) -> str:
    """A name for a path that says also on which computer it is."""
    return path.address if isinstance(path, RemotePath) else str(path)
