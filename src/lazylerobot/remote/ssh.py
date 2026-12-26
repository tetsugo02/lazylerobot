"""Connect to another computer with the ``ssh`` that is installed, and as it is configured."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from lazylerobot.remote.sftp import ConnectionLost, Sftp

CONFIG = "~/.ssh/config"

OPTIONS = (
    ("Compression", "yes"),  # the description of a dataset gets much smaller, video does not
    ("ServerAliveInterval", "15"),  # to notice when the connection is gone
    ("ServerAliveCountMax", "3"),
    ("ControlPersist", "no"),
    # What the user may have set for logging in, and what would get in the way here.
    ("ClearAllForwardings", "yes"),
    ("RemoteCommand", "none"),
    ("RequestTTY", "no"),
)


def hosts(config: Path | None = None) -> list[str]:
    """The names in the configuration of ssh, in their order, without patterns."""
    found: dict[str, None] = {}
    _read(config or Path(CONFIG).expanduser(), found, set())
    return list(found)


def _read(config: Path, found: dict[str, None], seen: set[Path]) -> None:
    if config in seen:
        return
    seen.add(config)
    try:
        lines = config.read_text(errors="replace").splitlines()
    except OSError:
        return
    for line in lines:
        match = re.match(r"\s*(host|include)(?:\s*=\s*|\s+)(.*)", line, re.IGNORECASE)
        if match is None:
            continue
        try:
            words = shlex.split(match[2], comments=True)
        except ValueError:  # a quote that does not end
            continue
        if match[1].lower() == "host":
            found.update(dict.fromkeys(w for w in words if not re.search(r"[*?!]", w)))
            continue
        for word in words:
            path = Path(CONFIG).expanduser().parent / Path(word).expanduser()
            for other in sorted(path.parent.glob(path.name)):
                _read(other, found, seen)


class CannotConnect(ConnectionError):
    pass


class Connection:
    """Everything goes through one connection, so that a password is asked for only once.

    To be made while the terminal is as usual: ssh asks there for whatever it needs.
    """

    def __init__(self, host: str) -> None:
        self.host, self.prefix = host, f"{host}:"
        # The name of a socket has to be short, and the usual folder on macOS is not.
        self._folder = Path(tempfile.mkdtemp(prefix="lazylerobot-", dir="/tmp"))
        self._socket, self._log = self._folder / "s", self._folder / "log"
        self._master: subprocess.Popen[bytes] | None = None
        try:
            self._connect()
            self.sftp = Sftp(self.command("-s", host, "sftp"))
        except ConnectionLost as error:
            self.close()
            raise CannotConnect(f"{host}: {error}") from error
        except BaseException:
            self.close()
            raise

    def command(self, *arguments: str) -> list[str]:
        """Something to run through this connection."""
        options = [f"-o{name}={value}" for name, value in OPTIONS]
        return ["ssh", *options, "-S", str(self._socket), *arguments]

    def _connect(self) -> None:
        if not shutil.which("ssh"):
            raise CannotConnect("ssh is not installed")
        if self.host.startswith("-"):  # it would be taken for an option
            raise CannotConnect(f"{self.host} is not the name of a computer")
        log = ["-E", str(self._log)]
        self._master = subprocess.Popen(
            self.command("-M", "-N", *log, self.host),
            stdin=subprocess.DEVNULL,  # it asks on the terminal itself
            stdout=subprocess.DEVNULL,
        )
        while not self._answers():
            if self._master.poll() is not None:
                raise CannotConnect(self._why())
            time.sleep(0.05)

    def _answers(self) -> bool:
        if not self._socket.exists():
            return False
        check = subprocess.run(
            self.command("-O", "check", self.host), capture_output=True, check=False
        )
        return check.returncode == 0

    def _why(self) -> str:
        try:
            lines = self._log.read_text(errors="replace").split("\n")
        except OSError:
            lines = []
        said = [line.strip() for line in lines if line.strip()]
        return said[-1] if said else f"ssh could not connect to {self.host}"

    def close(self) -> None:
        if hasattr(self, "sftp"):
            self.sftp.close()
        if self._master is not None and self._master.poll() is None:
            self._master.terminate()
            try:
                self._master.wait(2)
            except subprocess.TimeoutExpired:
                self._master.kill()
                self._master.wait()
        shutil.rmtree(self._folder, ignore_errors=True)


def split_address(text: str) -> tuple[str, str] | None:
    """The computer and the path in ``HOST:PATH``, as for scp. None for a path on this one."""
    host, colon, path = text.partition(":")
    if not colon or not host or "/" in host or os.path.exists(text):
        return None
    return host, path
