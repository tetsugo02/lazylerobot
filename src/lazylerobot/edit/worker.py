"""Run long work in a process of its own (``python -m lazylerobot.edit.worker``).

The work imports torch, and what LeRobot and FFmpeg print would otherwise land on the screen
of the TUI. The two processes talk in JSON lines.
"""

from __future__ import annotations

import importlib
import json
import multiprocessing
import os
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import IO, Any

JOBS = {"save": "lazylerobot.edit.save", "upload": "lazylerobot.edit.upload"}
"""The modules whose ``perform`` does the work."""


class SaveError(Exception):
    """Nothing was changed; the message says why."""


class Cancelled(SaveError):
    """The user stopped the work. Nothing was changed."""


class Task:
    """The work in a child process, which can be cancelled until the result is put in place."""

    def __init__(
        self, job: str, request: Mapping[str, Any], log: Path, scratch: Path | None = None
    ) -> None:
        self._request, self._log, self._scratch = {"job": job, **request}, log, scratch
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
        environment = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "TQDM_DISABLE": "1"}
        self._log.parent.mkdir(parents=True, exist_ok=True)
        with self._log.open("w") as errors:
            with self._lock:
                if self._cancelled:
                    raise Cancelled("cancelled")
                process = self._process = subprocess.Popen(
                    [sys.executable, "-m", "lazylerobot.edit.worker"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=errors,
                    text=True,
                    env=environment,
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
        raise SaveError(f"it stopped unexpectedly; see {self._log}")

    @staticmethod
    def _tell(orders: IO[str], text: str) -> None:
        try:
            orders.write(text + "\n")
            orders.flush()
        except BrokenPipeError:
            pass  # it is gone already; reading its answers says so


def _main() -> int:
    # The messages get a private copy of stdout; whatever libraries print goes to the log.
    with os.fdopen(os.dup(1), "w", buffering=1) as messages:
        os.dup2(2, 1)
        # LeRobot starts processes to encode in parallel. Forking one with threads can hang.
        multiprocessing.set_start_method("spawn")

        def send(**message: object) -> None:
            messages.write(json.dumps(message) + "\n")

        def wait_for_go() -> None:
            send(ready=True)
            if sys.stdin.readline().strip() != "go":  # the program is gone
                raise Cancelled("cancelled")

        request = json.loads(sys.stdin.readline())
        perform = importlib.import_module(JOBS[request["job"]]).perform
        try:
            send(done=perform(request, lambda text: send(progress=text), wait_for_go))
        except Exception as error:
            import traceback

            traceback.print_exc()
            send(error=str(error) or type(error).__name__)
            return 1
        return 0


if __name__ == "__main__":
    sys.exit(_main())
