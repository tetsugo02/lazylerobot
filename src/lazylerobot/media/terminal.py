"""Find out what the terminal can show, by asking it before the TUI starts."""

from __future__ import annotations

import base64
import os
import re
import select
import subprocess
import tempfile
import termios
import time
import tty
from dataclasses import dataclass
from typing import Literal

from lazylerobot.media.kitty import TEMPORARY_PREFIX, Transfer, command
from lazylerobot.media.pacing import Asks

ImageMode = Literal["kitty", "blocks"]

PLACEHOLDER_TERMINALS = ("ghostty", "kitty")
"""Terminals known to draw Unicode placeholders. Others answer the Kitty query too, and
would show boxes; ``--images kitty`` is there to try them."""

_NAME = re.compile(rb"\x1bP>\|([^\x1b]*)\x1b\\")
_CELL = re.compile(rb"\x1b\[6;(\d+);(\d+)t")
_ATTRIBUTES = re.compile(rb"\x1b\[\?[\d;]*c")
_DEFAULT_CELL = (10, 20)


@dataclass(frozen=True)
class Terminal:
    images: ImageMode
    transfer: Transfer = Transfer.DIRECT
    cell: tuple[int, int] = _DEFAULT_CELL
    """Width and height of a character in pixels."""
    name: str = ""
    tmux: bool = False
    remote: bool = False
    has_keyboard: bool = True
    """In tmux: whether what is typed goes to the pane of this program, at the start."""

    @property
    def asks(self) -> Asks:
        """When it can be asked whether it has read everything.

        Tmux would answer by itself, and at once, but pictures go through it to the terminal
        around it. When that one answers, tmux takes it for something that was typed, and
        hands it to the pane that has the keyboard. That is this one only for sure when the
        program has just been started in it.
        """
        if not (self.tmux and self.images == "kitty"):
            return "always"
        return "once" if self.has_keyboard else "never"


def is_remote() -> bool:
    return bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"))


def detect(images: Literal["auto", "kitty", "blocks"] = "auto") -> Terminal:
    remote = is_remote()
    if os.environ.get("TMUX"):
        name, passes, has_keyboard = _ask_tmux()
        capable = passes and any(known in name for known in PLACEHOLDER_TERMINALS)
        mode: ImageMode = (
            "kitty" if images == "kitty" or (images == "auto" and capable) else "blocks"
        )
        return Terminal(mode, name=name, tmux=True, remote=remote, has_keyboard=has_keyboard)

    with tempfile.NamedTemporaryFile(prefix=TEMPORARY_PREFIX, delete=False) as file:
        file.write(b"\0\0\0")
    try:
        answer = _ask(_questions(None if remote else file.name))
    finally:
        # The terminal deletes the file when it reads it.
        if os.path.exists(file.name):
            os.unlink(file.name)
    return interpret(answer, images, remote)


def interpret(answer: bytes, images: Literal["auto", "kitty", "blocks"], remote: bool) -> Terminal:
    found = _NAME.search(answer)
    name = found.group(1).decode(errors="replace").lower() if found else ""
    if not name:
        name = os.environ.get("TERM", "").lower()
    size = _CELL.search(answer)
    cell = (int(size.group(2)), int(size.group(1))) if size else _DEFAULT_CELL
    if 0 in cell:
        cell = _DEFAULT_CELL
    capable = b"\x1b_Gi=31;OK" in answer and any(t in name for t in PLACEHOLDER_TERMINALS)
    transfer = Transfer.FILE if b"\x1b_Gi=32;OK" in answer else Transfer.DIRECT
    return Terminal(_choose(images, capable), transfer, cell, name, remote=remote)


def _choose(images: Literal["auto", "kitty", "blocks"], capable: bool) -> ImageMode:
    if images == "auto":
        return "kitty" if capable else "blocks"
    return images


def _questions(file: str | None) -> bytes:
    asked = command("i=31,s=1,v=1,a=q,t=d,f=24", "AAAA")
    if file is not None:
        path = base64.standard_b64encode(file.encode()).decode()
        asked += command("i=32,s=1,v=1,a=q,t=t,f=24", path)
    # Name, cell size, and last the attributes every terminal answers: that ends the wait.
    return (asked + "\x1b[>0q\x1b[16t\x1b[c").encode()


def _ask(questions: bytes, timeout: float = 1.0) -> bytes:
    try:
        terminal = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        return b""
    try:
        settings = termios.tcgetattr(terminal)
        try:
            tty.setraw(terminal)
            os.write(terminal, questions)
            answer, deadline = b"", time.monotonic() + timeout
            while (left := deadline - time.monotonic()) > 0:
                if select.select([terminal], [], [], left)[0]:
                    answer += os.read(terminal, 4096)
                if _ATTRIBUTES.search(answer):
                    break
            return answer
        finally:
            termios.tcsetattr(terminal, termios.TCSAFLUSH, settings)
    except termios.error:
        return b""
    finally:
        os.close(terminal)


def _ask_tmux() -> tuple[str, bool, bool]:
    """The terminal around tmux, whether pictures can pass, and whether this pane has the
    keyboard."""

    def tmux(*arguments: str) -> str:
        try:
            done = subprocess.run(
                ["tmux", *arguments], capture_output=True, text=True, timeout=2, check=False
            )
        except (OSError, subprocess.SubprocessError):
            return ""
        return done.stdout.strip().lower()

    name = tmux("display-message", "-p", "#{client_termtype} #{client_termname}")
    passes = tmux("show-options", "-Apv", "allow-passthrough") in ("on", "all")
    # Without a target, tmux would tell of the pane that has the keyboard, whichever that is.
    pane = os.environ.get("TMUX_PANE", "")
    state = tmux("display-message", "-p", "-t", pane, "#{pane_active}#{window_active}")
    return name, passes, state == "11"
