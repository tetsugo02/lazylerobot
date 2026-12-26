"""A stand-in for ssh, for a computer that is this one: started in its place by the tests.

FAR_HOME is the home there. FAR_SERVER is the program that serves files; without it, a small
one in here does, which writes what is read to FAR_LOG and sends at most FAR_MOST bytes.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import signal
import stat
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import IO

HOME = os.environ["FAR_HOME"]


def main(arguments: list[str]) -> int:
    values: dict[str, str] = {}
    rest = []
    while arguments:
        word = arguments.pop(0)
        if word in ("-S", "-E", "-O"):
            values[word] = arguments.pop(0)
        elif word in ("-M", "-N", "-s"):
            values[word] = ""
        elif not word.startswith("-o"):
            rest = [word, *arguments]
            break
    host, socket = rest[0], Path(values["-S"])
    if values.get("-O") == "check":
        return 0 if socket.exists() else 255
    if "-M" in values:
        if host == "nobody":
            Path(values["-E"]).write_text("ssh: Could not resolve hostname nobody\r\n")
            return 255
        signal.signal(signal.SIGTERM, lambda *_: sys.exit())
        try:
            socket.touch()
            while True:
                signal.pause()
        finally:
            socket.unlink(missing_ok=True)
    if not socket.exists():
        return 255
    if "-s" in values:
        if host == "no-files":
            return 1
        if server := os.environ.get("FAR_SERVER"):
            os.chdir(HOME)
            os.execv(server, [server, "-R"])
        return serve()
    there = {**os.environ, "HOME": HOME, "SHELL": "/bin/sh"}
    if host == "bare":  # lazylerobot is not installed there
        there["PATH"] = "/usr/bin:/bin"
    return run(["sh", "-c", " ".join(rest[1:])], there)


def run(command: list[str], environment: dict[str, str]) -> int:
    """As sshd does it: in a session of its own, which hears of it when this process ends."""
    pipe = subprocess.PIPE
    process = subprocess.Popen(
        command, stdin=pipe, stdout=pipe, env=environment, cwd=HOME, start_new_session=True
    )
    assert process.stdin is not None and process.stdout is not None

    def pass_on(source: int, sink: IO[bytes]) -> None:
        with contextlib.suppress(OSError), sink:
            while data := os.read(source, 65536):
                sink.write(data)
                sink.flush()

    threading.Thread(target=pass_on, args=(0, process.stdin), daemon=True).start()
    pass_on(process.stdout.fileno(), sys.stdout.buffer)
    return process.wait()


def serve() -> int:
    log, most = os.environ.get("FAR_LOG"), int(os.environ.get("FAR_MOST", "1000000"))
    handles: dict[bytes, tuple[str, int, list[str]]] = {}
    numbers = itertools.count()
    source, sink = sys.stdin.buffer, sys.stdout.buffer

    def text(value: bytes) -> bytes:
        return struct.pack(">I", len(value)) + value

    def attributes(found: os.stat_result) -> bytes:
        known = (0b1111, found.st_size, found.st_uid, found.st_gid, found.st_mode)
        return struct.pack(">IQIIIII", *known, int(found.st_atime), int(found.st_mtime))

    while size := source.read(4):
        packet = source.read(struct.unpack(">I", size)[0])
        kind = packet[0]
        if kind == 1:
            answer = struct.pack(">BI", 2, 3)
        else:
            number, length = packet[1:5], struct.unpack(">I", packet[5:9])[0]
            value, more = packet[9 : 9 + length], packet[9 + length :]
            path = os.path.join(HOME, os.fsdecode(value))
            try:
                if kind == 16:
                    name = text(os.fsencode(os.path.realpath(path)))
                    answer = b"\x68" + number + struct.pack(">I", 1) + name * 2 + bytes(4)
                elif kind == 17:
                    answer = b"\x69" + number + attributes(os.stat(path))
                elif kind in (3, 11):
                    handle = str(next(numbers)).encode()
                    names = [".", "..", *os.listdir(path)] if kind == 11 else []
                    handles[handle] = (path, os.open(path, os.O_RDONLY), names)
                    answer = b"\x66" + number + text(handle)
                elif kind == 12:
                    path, _, names = handles[value]
                    some, names[:] = names[:3], names[3:]
                    if not some:
                        raise EOFError
                    answer = b"\x68" + number + struct.pack(">I", len(some))
                    for item in some:
                        found = os.lstat(os.path.join(path, item))
                        answer += text(os.fsencode(item)) + text(b"-rw as ls does")
                        answer += attributes(found)
                elif kind == 5:
                    path, file, _ = handles[value]
                    start, count = struct.unpack(">QI", more)
                    if stat.S_ISDIR(os.fstat(file).st_mode):
                        raise PermissionError
                    data = os.pread(file, min(count, most), start)
                    if log:
                        with open(log, "a") as lines:
                            print(json.dumps([path, start, len(data)]), file=lines)
                    if not data:
                        raise EOFError
                    answer = b"\x67" + number + text(data)
                else:
                    os.close(handles.pop(value)[1])
                    answer = b"\x65" + number + struct.pack(">I", 0) + text(b"") * 2
            except (OSError, EOFError) as error:
                codes = {EOFError: 1, FileNotFoundError: 2, PermissionError: 3}
                code = struct.pack(">I", codes.get(type(error), 4))
                answer = b"\x65" + number + code + text(str(error).encode()) + text(b"")
        sink.write(struct.pack(">I", len(answer)) + answer)
        sink.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
