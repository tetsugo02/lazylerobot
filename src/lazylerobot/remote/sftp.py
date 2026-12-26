"""A client for SFTP, as far as datasets need it: look at folders, and read parts of files.

It talks to a process, usually ``ssh HOST -s sftp``. Many questions can be under way at a time,
which is what makes it quick when the other computer is far away. This is version 3, the one
that OpenSSH speaks: https://datatracker.ietf.org/doc/html/draft-ietf-secsh-filexfer-02
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import struct
import subprocess
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass

INIT, OPEN, CLOSE, READ, OPENDIR, READDIR, REALPATH, STAT = 1, 3, 4, 5, 11, 12, 16, 17
STATUS, HANDLE, DATA, NAME, ATTRIBUTES = 101, 102, 103, 104, 105

END_OF_FILE = 1
ERRORS = {2: errno.ENOENT, 3: errno.EACCES}
"""What the numbers in an answer mean. All others only say that it did not work."""


class ConnectionLost(ConnectionError):
    """The process at this end is gone, and with it everything that was asked."""


@dataclass(frozen=True)
class Attributes:
    size: int = 0
    mode: int = 0
    changed: int = 0
    """In seconds since 1970."""

    @property
    def is_folder(self) -> bool:
        return stat.S_ISDIR(self.mode)

    @property
    def is_link(self) -> bool:
        return stat.S_ISLNK(self.mode)


class Answer:
    """Its fields are taken out one after the other."""

    def __init__(self, data: bytes) -> None:
        self.kind = data[0]
        self._data, self._at = data, 5  # after the kind and the number of the question

    @property
    def is_end(self) -> bool:
        """Whether it says that there is no more to come."""
        return self.kind == STATUS and self._data[5:9] == struct.pack(">I", END_OF_FILE)

    def number(self) -> int:
        value: int = struct.unpack_from(">I", self._data, self._at)[0]
        self._at += 4
        return value

    def bytes(self) -> bytes:
        size = self.number()
        self._at += size
        return self._data[self._at - size : self._at]

    def attributes(self) -> Attributes:
        size = mode = changed = 0
        flags = self.number()
        if flags & 1:
            size = self.number() << 32 | self.number()
        if flags & 2:  # who it belongs to
            self._at += 8
        if flags & 4:
            mode = self.number()
        if flags & 8:
            self._at += 4  # when it was read
            changed = self.number()
        if flags & 1 << 31:
            for _ in range(self.number()):
                self.bytes(), self.bytes()
        return Attributes(size, mode, changed)


@dataclass(frozen=True)
class Pending[T]:
    """Something that has been asked for. The answer may take a while."""

    packet: Future[bytes]
    read: Callable[[Answer], T]

    def result(self) -> T:
        """Can be asked for again and again."""
        return self.read(Answer(self.packet.result()))


class Sftp:
    """Safe to use from several threads."""

    block = 32768
    """Bytes that are best asked for at a time. Every server sends at least this many."""

    def __init__(self, command: Sequence[str]) -> None:
        self.received = 0
        """How many bytes have arrived."""
        self._waiting: dict[int, Future[bytes]] = {}
        self._asked = 0
        self._lock = threading.Lock()
        self._lost = False
        self._process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # no key that is pressed here may end it
        )
        self._send(struct.pack(">BI", INIT, 3))
        try:
            self._receive()  # the version: there is no other one in use
        except (OSError, struct.error) as error:
            self.close()
            raise ConnectionLost("it does not let files be read (SFTP)") from error
        threading.Thread(target=self._listen, name="sftp", daemon=True).start()

    def close(self) -> None:
        self._process.kill()
        self._process.wait()
        for pipe in (self._process.stdin, self._process.stdout):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()

    def _send(self, packet: bytes) -> None:
        assert self._process.stdin is not None
        self._process.stdin.write(struct.pack(">I", len(packet)) + packet)
        self._process.stdin.flush()

    def _receive(self) -> bytes:
        assert self._process.stdout is not None
        size: int = struct.unpack(">I", self._process.stdout.read(4))[0]
        packet = self._process.stdout.read(size)
        if len(packet) < max(size, 5):
            raise EOFError
        self.received += 4 + size
        return packet

    def _listen(self) -> None:
        try:
            while True:
                packet = self._receive()
                number: int = struct.unpack_from(">I", packet, 1)[0]
                with self._lock:
                    waiting = self._waiting.pop(number)
                waiting.set_result(packet)
        except (OSError, EOFError, ValueError, KeyError, struct.error):
            with self._lock:
                self._lost, left = True, list(self._waiting.values())
                self._waiting.clear()
            for waiting in left:
                waiting.set_exception(ConnectionLost("the connection is lost"))

    def ask(self, kind: int, *fields: bytes) -> Future[bytes]:
        answer: Future[bytes] = Future()
        with self._lock:
            if self._lost:
                raise ConnectionLost("the connection is lost")
            self._asked += 1
            self._waiting[self._asked] = answer
            try:
                self._send(struct.pack(">BI", kind, self._asked) + b"".join(fields))
            except OSError:  # the listener notices it too, and tells everybody
                pass
        return answer

    # --- what can be asked. A file or folder that is not there raises OSError as usual.

    def real(self, path: str) -> Pending[str]:
        """Without links and dots, and starting from the home of the user."""

        def read(answer: Answer) -> str:
            _expect(NAME, answer, path)
            answer.number()
            return os.fsdecode(answer.bytes())

        return Pending(self.ask(REALPATH, _text(path)), read)

    def stat(self, path: str) -> Pending[Attributes]:
        def read(answer: Answer) -> Attributes:
            _expect(ATTRIBUTES, answer, path)
            return answer.attributes()

        return Pending(self.ask(STAT, _text(path)), read)

    def folder(self, path: str) -> dict[str, Attributes]:
        """What is in a folder. Links are not followed."""
        handle = self._handle(OPENDIR, path).result()
        found: dict[str, Attributes] = {}
        try:
            while True:
                # The second one is asked before it is known whether there is more: there
                # mostly is not, and this saves a way there and back.
                for answer in [self.ask(READDIR, _bytes(handle)) for _ in range(2)]:
                    names = Answer(answer.result())
                    if names.is_end:
                        return found
                    _expect(NAME, names, path)
                    for _ in range(names.number()):
                        name = os.fsdecode(names.bytes())
                        names.bytes()  # as ``ls -l`` shows it
                        attributes = names.attributes()
                        if name not in (".", ".."):
                            found[name] = attributes
        finally:
            self.release(handle)

    def open(self, path: str) -> Pending[bytes]:
        """A handle, with which the file can be read."""
        return self._handle(OPEN, path, struct.pack(">II", 1, 0))

    def read(self, handle: bytes, start: int, size: int) -> Pending[bytes]:
        """Can be less than asked for. Nothing comes after the end of the file."""

        def read(answer: Answer) -> bytes:
            if answer.is_end:
                return b""
            _expect(DATA, answer, None)
            return answer.bytes()

        return Pending(self.ask(READ, _bytes(handle), struct.pack(">QI", start, size)), read)

    def release(self, handle: bytes) -> None:
        self.ask(CLOSE, _bytes(handle))

    def _handle(self, kind: int, path: str, *fields: bytes) -> Pending[bytes]:
        def read(answer: Answer) -> bytes:
            _expect(HANDLE, answer, path)
            return answer.bytes()

        return Pending(self.ask(kind, _text(path), *fields), read)


def _bytes(value: bytes) -> bytes:
    return struct.pack(">I", len(value)) + value


def _text(value: str) -> bytes:
    return _bytes(os.fsencode(value))


def _expect(kind: int, answer: Answer, path: str | None) -> None:
    if answer.kind == kind:
        return
    number = answer.number() if answer.kind == STATUS else 0
    code = ERRORS.get(number, errno.EIO)
    raise OSError(code, os.strerror(code), path)
