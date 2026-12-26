"""Run long work in a process of its own, on the computer that has the dataset. For one that is on
the Hugging Face Hub, that is this computer, and the work begins with a download.

The work imports torch, and what LeRobot and FFmpeg print would otherwise land on the screen
of the TUI. The two processes talk in JSON lines. On this computer the other one is
``python -m lazylerobot.edit.worker``; on another one it is ``lazylerobot --worker``, started
through ssh, and it can be of another version.
"""

from __future__ import annotations

import contextlib
import importlib
import json
import multiprocessing
import os
import queue
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import IO, Any

from lazylerobot import __version__
from lazylerobot.remote.files import connection_of, told

JOBS = {
    "save": "lazylerobot.edit.save",
    "upload": "lazylerobot.edit.upload",
    "ask": "lazylerobot.edit.surroundings",
}
"""The modules whose ``perform`` does the work."""

PROTOCOL = 1
"""Goes up when versions before no longer understand what is said."""

LONGEST_LOG = 1_000_000

INSTALL = "uv tool install 'lazylerobot[lerobot]'"
UPGRADE = "uv tool upgrade lazylerobot"

# What only a login shell knows is often where the program is. uv puts it into ~/.local/bin.
_START = 'PATH="$PATH:$HOME/.local/bin"; exec lazylerobot --worker'
START_THERE = f'exec "$SHELL" -lc {shlex.quote(f"exec sh -c {shlex.quote(_START)}")}'


class SaveError(Exception):
    """Nothing was changed; the message says why."""


class Cancelled(SaveError):
    """The user stopped the work. Nothing was changed."""


class Unsure(SaveError):
    """The other computer was told to put the result in place, and then not heard of again."""


class Task:
    """The work in a child process, which can be cancelled until the result is put in place."""

    def __init__(
        self,
        job: str,
        root: Path,
        request: Mapping[str, Any],
        log: Path,
        scratch: Path | None = None,
    ) -> None:
        self._request = {"job": job, "root": told(root), **request}
        self._log, self._scratch = log, scratch
        self._host, self._command = "", [sys.executable, "-m", "lazylerobot.edit.worker"]
        if (connection := connection_of(root)) is not None:
            self._host = connection.host
            self._command = connection.command(self._host, START_THERE)
        self._their_log = str(log)
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._cancelled = False
        self._committed = False

    def cancel(self) -> bool:
        """Stop, unless it is too late for that. Safe to call from another thread."""
        with self._lock:
            if self._committed:
                return False
            self._cancelled = True
            if self._process is not None:
                self._kill(self._process)
            return True

    @staticmethod
    def _kill(process: subprocess.Popen[str]) -> None:
        try:  # its session holds the processes that encode video, too
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # it has ended; macOS says "not permitted" until it has been waited for

    def messages(self) -> Iterator[dict[str, Any]]:
        self._log.parent.mkdir(parents=True, exist_ok=True)
        with self._log.open("w") as errors:
            with self._lock:
                if self._cancelled:
                    raise Cancelled("cancelled")
                process = self._process = subprocess.Popen(
                    self._command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=errors,
                    text=True,
                    env={**os.environ, **QUIET},
                    start_new_session=True,
                )
            try:
                yield from self._listen(process)
            finally:
                try:
                    self._kill(process)
                    process.wait()
                finally:
                    if self._scratch is not None:
                        shutil.rmtree(self._scratch, ignore_errors=True)

    def _listen(self, process: subprocess.Popen[str]) -> Iterator[dict[str, Any]]:
        assert process.stdin is not None and process.stdout is not None
        with process.stdin as orders, process.stdout as answers:
            self._greet(process, answers)
            self._tell(orders, json.dumps(self._request))
            for line in answers:
                message: dict[str, Any] = json.loads(line)
                if "error" in message:
                    raise SaveError(message["error"])
                if "ready" in message:
                    with self._lock:
                        if self._cancelled:
                            break
                        self._committed = True
                    self._tell(orders, "go")
                    continue
                yield message
                if "done" in message:
                    return
        if self._cancelled:
            raise Cancelled("cancelled")
        if self._committed and self._host:
            raise Unsure(
                f"The connection to {self._host} was lost while the result was put in place.\n"
                "Connect again and look: either everything is as it was, or all of it is saved."
            )
        raise SaveError(self._why(process))

    def _greet(self, process: subprocess.Popen[str], answers: IO[str]) -> None:
        for line in answers:
            try:
                hello = json.loads(line)
                theirs = hello["hello"]
            except (ValueError, KeyError, TypeError):
                continue  # a shell can have something to say, too
            if theirs == PROTOCOL:
                self._their_log = hello["log"] or self._their_log
                return
            where = f"On {self._host}" if theirs < PROTOCOL else "On this computer"
            raise SaveError(f"lazylerobot has different versions. {where}, run\n\n{UPGRADE}")
        if self._cancelled:
            raise Cancelled("cancelled")
        raise SaveError(self._why(process))

    def _why(self, process: subprocess.Popen[str]) -> str:
        """What can be said when it has ended without saying anything itself."""
        code = process.wait()
        if self._host and code == 127:
            return f"To do this, lazylerobot is needed on {self._host}. There, run\n\n{INSTALL}"
        if self._host and code == 2:  # it does not know --worker
            return f"lazylerobot on {self._host} is too old. There, run\n\n{UPGRADE}"
        if self._host and code == 255:
            return f"the connection to {self._host} is lost"
        log = f"{self._host}:{self._their_log}" if self._host else self._their_log
        return f"it stopped unexpectedly; see {log}"

    @staticmethod
    def _tell(orders: IO[str], text: str) -> None:
        try:
            orders.write(text + "\n")
            orders.flush()
        except BrokenPipeError:
            pass  # it is gone already; reading its answers says so


# --- the other side


QUIET = {"CUDA_VISIBLE_DEVICES": "", "TQDM_DISABLE": "1"}

LEFTOVERS: list[Path] = []
"""What is to be removed when the work is broken off."""


def _stop() -> None:
    """End at once, together with the processes that help, and leave nothing behind."""
    for path in LEFTOVERS:  # by a process that is still there when nobody writes to it any more
        subprocess.Popen(
            ["sh", "-c", 'sleep 1; rm -rf -- "$1"', "sh", str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    if os.getpgrp() == os.getpid():
        os.killpg(os.getpid(), signal.SIGKILL)
    os._exit(1)


class _Orders:
    """What the program says: the request, and at the end perhaps to go ahead. If it is gone
    before that, so that nobody waits for the work any more, the work is broken off."""

    def __init__(self) -> None:
        self.request: dict[str, Any] = json.loads(sys.stdin.readline())
        self.goes = False
        self._said: queue.SimpleQueue[str] = queue.SimpleQueue()
        threading.Thread(target=self._listen, name="orders", daemon=True).start()

    def _listen(self) -> None:
        for line in sys.stdin:
            self.goes = self.goes or line.strip() == "go"
            self._said.put(line.strip())
        if not self.goes:
            _stop()

    def wait(self) -> None:
        if self._said.get() != "go":
            raise Cancelled("cancelled")


def _main(log: Path | None = None) -> int:
    # The messages get a private copy of stdout; whatever libraries print goes to the log.
    messages = os.fdopen(os.dup(1), "w", buffering=1)
    try:
        os.dup2(2, 1)
        orders: _Orders | None = None

        def send(**message: object) -> None:
            try:
                messages.write(json.dumps(message) + "\n")
            except OSError:
                if orders is None or not orders.goes:
                    raise
                # From here on it is finished, whether somebody is there to hear of it or not.

        send(hello=PROTOCOL, version=__version__, log=None if log is None else str(log))
        orders = _Orders()
        # LeRobot starts processes to encode in parallel. Forking one with threads can hang.
        multiprocessing.set_start_method("spawn")

        def wait_for_go() -> None:
            send(ready=True)
            orders.wait()

        request = orders.request
        perform = importlib.import_module(JOBS[request["job"]]).perform
        try:
            result = perform(request, lambda text: send(progress=text), wait_for_go)
            print(f"done: {json.dumps(result)[:1000]}", file=sys.stderr, flush=True)
            send(done=result)
        except Exception as error:
            import traceback

            traceback.print_exc()
            send(error=str(error) or type(error).__name__)
            return 1
        return 0
    finally:
        with contextlib.suppress(OSError):  # what could not be sent is still in there
            messages.close()


def serve() -> int:
    """For a program on another computer, which has started this one through ssh."""
    from lazylerobot.edit.session import state_dir

    os.environ.update(QUIET)
    log = state_dir() / "save.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    # It is started for each question, too: what the last save has left in there has to stay.
    long = log.exists() and log.stat().st_size > LONGEST_LOG
    with log.open("w" if long else "a") as errors:
        os.dup2(errors.fileno(), 2)
    return _main(log)


if __name__ == "__main__":
    sys.exit(_main())
