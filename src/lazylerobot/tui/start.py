"""The screen before a dataset is open: write its path, or look around to find it."""

from __future__ import annotations

import asyncio
import posixpath
import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import PurePosixPath
from typing import ClassVar

from rich.columns import Columns
from rich.console import RenderableType
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal
from textual.events import Key
from textual.widgets import Footer, Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from lazylerobot.dataset.places import Folder, Place
from lazylerobot.dataset.reader import Dataset, DatasetError

COMMANDS = ("cd", "ls", "pwd")
"""All there is. Nothing is handed to a shell."""

INTRO = "Open a dataset: write its path, or look around with cd, ls and pwd. ● is a dataset."

MOST = 500
"""Folders that are shown at a time."""

LONGEST_PROMPT = 40


# --- what is written


@dataclass(frozen=True)
class Line:
    """A command and a path, or only a path."""

    command: str
    path: str

    @classmethod
    def read(cls, text: str) -> Line:
        text = text.lstrip()
        word, _, rest = text.partition(" ")
        if word in COMMANDS:
            return cls(word, _unquoted(rest.lstrip()))
        return cls("", _unquoted(text))

    def written(self) -> str:
        return f"{self.command} {self.path}" if self.command else self.path


def _unquoted(path: str) -> str:
    """Spaces need no quotes here. But a folder that is dropped on a terminal comes with them."""
    if path[:1] in ("'", '"'):
        return path[1:].rstrip().removesuffix(path[0])
    return re.sub(r"\\(.)", r"\1", path)


def split(path: str) -> tuple[str, str]:
    """The folder in a path, and what there is of a name in that folder."""
    at = path.rfind("/") + 1
    if path == "~" or path[at:] == "..":
        return f"{path}/", ""
    return path[:at], path[at:]


def resolve(path: str, here: PurePosixPath, home: PurePosixPath) -> PurePosixPath:
    """Where a path leads. As in a shell, ``..`` leads back out of a link by which one came."""
    full = home / path[2:] if path == "~" or path.startswith("~/") else here / path
    return PurePosixPath("/" + posixpath.normpath(full).lstrip("/"))


def matching(folders: Sequence[Folder], name: str) -> list[Folder]:
    """The folders whose name begins like this. Capital letters only count if they help."""
    if not name.startswith("."):
        folders = [folder for folder in folders if not folder.name.startswith(".")]
    exactly = [folder for folder in folders if folder.name.startswith(name)]
    return exactly or [f for f in folders if f.name.lower().startswith(name.lower())]


def shared_beginning(folders: Sequence[Folder]) -> str:
    """What the names of all these folders begin with."""
    names = [folder.name for folder in folders]
    first, last = min(names), max(names)  # those between them begin like both
    same = 0
    while same < min(len(first), len(last)) and first[same] == last[same]:
        same += 1
    return first[:same]


def shortened(path: PurePosixPath, home: PurePosixPath) -> str:
    """A path for the prompt. Of a long one, the end tells more than the beginning."""
    text = str(path)
    if path.is_relative_to(home):
        text = str("~" / path.relative_to(home))
    return text if len(text) <= LONGEST_PROMPT else f"…{text[1 - LONGEST_PROMPT :]}"


# --- the screen


async def in_background[T](call: Callable[[], T]) -> T:
    """Like ``asyncio.to_thread``, but the program can end before the call does: a folder
    that is on another computer may never answer."""
    loop = asyncio.get_running_loop()
    future: asyncio.Future[T] = loop.create_future()

    def deliver(put: Callable[[], None]) -> None:
        if not future.done():  # nobody may be waiting any more
            put()

    def run() -> None:
        try:
            put = partial(future.set_result, call())
        except Exception as error:
            put = partial(future.set_exception, error)
        if not loop.is_closed():
            loop.call_soon_threadsafe(deliver, put)

    threading.Thread(target=run, daemon=True).start()
    return await future


class PathLine(Input):
    """Handles its keys itself. The bindings only show them: Textual looks for a binding
    after the key has gone all the way up, and by then letters typed later would be written.
    Over a slow connection, much arrives at once."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("tab", "app.complete", "Complete"),
        Binding("up", "app.move(-1)", "Previous", show=False),
        Binding("down", "app.move(1)", "Next", show=False),
        Binding("enter", "app.run", "Open"),
        Binding("escape", "app.leave", "Quit"),
    ]
    OWN: ClassVar[dict[str, str]] = {b.key: b.action for b in BINDINGS if isinstance(b, Binding)}

    async def on_key(self, event: Key) -> None:
        if action := self.OWN.get(event.key):
            event.stop()
            event.prevent_default()
            await self.run_action(action)


class ChooseDataset(App[Dataset]):
    """Ends with the dataset, or with None when the user has left."""

    TITLE = "lazylerobot"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #said {
        height: auto; max-height: 50%; padding: 0 1; background: $background;
        overflow-x: hidden; scrollbar-size: 0 0;
    }
    #line { height: 1; padding: 0 1; }
    #prompt { width: auto; color: $accent; }
    PathLine { width: 1fr; background: $background; }
    #choices {
        height: 1fr; border: none; padding: 0 1; background: $background;
        text-wrap: nowrap; text-overflow: ellipsis;
    }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+q,ctrl+c", "quit", "Quit", show=False, priority=True)
    ]

    def __init__(self, place: Place, here: PurePosixPath) -> None:
        super().__init__()
        self.place, self.here = place, here
        self.said = RichLog(id="said", wrap=True, min_width=1)
        self.prompt = Static(id="prompt", markup=False)
        self.line = PathLine(compact=True, placeholder="path/to/dataset")
        self.choices = OptionList(id="choices", markup=False)
        self.said.can_focus = self.choices.can_focus = False
        self._home = place.home()
        self._known: dict[PurePosixPath, list[Folder]] = {}
        """The folders that have been read since the last line."""
        self._reading: PurePosixPath | None = None
        self._found: list[Folder] = []
        """Those in the list, from top to bottom."""
        self._listed_for: str | None = None
        """What was written when the list was made; None when it has to be made again."""
        self._picked = False
        """Whether the user has gone to a line of the list. Else it is only a proposal."""
        self._completing: str | None = None
        """What was to be completed when it was not known yet which folders there are."""
        self._turn = asyncio.Lock()

    def compose(self) -> ComposeResult:
        yield self.said
        with Horizontal(id="line"):
            yield self.prompt
            yield self.line
        yield self.choices
        yield Footer()

    def on_mount(self) -> None:
        self.line.focus()
        self._say(Text(INTRO, "dim"))
        self._go(self.here)
        self._list()

    def _say(self, what: RenderableType) -> None:
        self.said.write(what, expand=True)  # else it is made for 80 columns

    def _resolve(self, path: str) -> PurePosixPath:
        return resolve(path, self.here, self._home)

    def _go(self, path: PurePosixPath) -> None:
        self.here = path
        self.prompt.update(f"{shortened(path, self._home)} > ")

    def _write(self, text: str) -> None:
        self.line.value = text
        self.line.cursor_position = len(text)
        self._list()

    # --- the list below the line

    def on_input_changed(self, event: Input.Changed) -> None:
        self._list()

    def _list(self) -> bool:
        """Show the folders that what is written can still become. Returns False when they
        have to be read first; the list then follows."""
        text = self.line.value
        if text == self._listed_for:
            return True
        start, name = split(Line.read(text).path)
        path = self._resolve(start)
        folders = self._known.get(path)
        found = matching(folders or [], name)
        self._found, self._picked = found[:MOST], False
        self.choices.clear_options()
        self.choices.add_options(_option(folder) for folder in self._found)
        if left := len(found[MOST:]):
            self.choices.add_option(Option(f"  ... and {left} more", disabled=True))
        self.choices.highlighted = 0 if name and self._found else None
        if folders is not None:
            self._listed_for = text
            return True
        self._listed_for = None
        if path != self._reading:
            self._reading = path
            self._read(path)
        return False

    @work(exclusive=True, group="read")
    async def _read(self, path: PurePosixPath) -> None:
        try:
            self._known[path] = await in_background(partial(self.place.folders, path))
        except OSError:  # the user is told when going there
            self._known[path] = []
        self._reading = None
        if self._list() and self._completing == self.line.value:
            self.action_complete()
        self._completing = None

    def action_move(self, lines: int) -> None:
        self._list()
        if not self._found:
            return
        at = self.choices.highlighted
        if at is None:
            at = -1 if lines > 0 else len(self._found)
        self.choices.highlighted = (at + lines) % len(self._found)
        self._picked = True

    def action_complete(self) -> None:
        """Write what all proposals have in common; if that is written already, take one."""
        text = self.line.value
        if not self._list():
            self._completing = text
            return
        line = Line.read(text)
        at = 0 if len(self._found) == 1 else self.choices.highlighted
        if line.command == "pwd" or not self._found:
            return
        start, name = split(line.path)
        shared = shared_beginning(self._found)
        if len(self._found) > 1 and not self._picked and len(shared) > len(name):
            self._write(Line(line.command, start + shared).written())
        elif at is not None:
            folder = self._found[at]
            path = start + folder.name + ("" if folder.is_dataset else "/")
            self._write(Line(line.command, path).written())

    # --- what is done with a line

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.choices.highlighted = event.option_index
        self._picked = True
        self.action_run()

    def action_run(self) -> None:
        self._list()
        text, picked = self.line.value, None
        if self._picked and self.choices.highlighted is not None:
            start, _ = split(Line.read(text).path)
            picked = start + self._found[self.choices.highlighted].name
        if text.strip() or picked:
            self._write("")
            self._obey(text, picked)

    @work(group="lines")
    async def _obey(self, text: str, picked: str | None) -> None:
        """Do what a line says, after the lines before it."""
        async with self._turn:
            if self.return_value is not None:  # a dataset is open: too late for more
                return
            line = Line.read(text)
            if line.command != "pwd":
                line = replace(line, path=picked or await self._meant(line.path.strip()))
            self._say(Text.assemble((str(self.prompt.content), "dim"), line.written()))
            self._known.clear()  # there can be new folders by now
            try:
                if dataset := await self._do(line):
                    self.exit(dataset)
                    return
            except (DatasetError, OSError, ValueError) as error:
                self._say(Text(_reason(error), "red"))
                if not self.line.value:
                    self._write(text)  # to be corrected
            self._listed_for = None
            self._list()

    async def _meant(self, path: str) -> str:
        """The path itself, or if there is no such folder, the first one that begins like it."""
        start, name = split(path)
        there = await in_background(partial(self.place.find, self._resolve(path)))
        if there or not name:
            return path
        try:
            folders = await in_background(partial(self.place.folders, self._resolve(start)))
        except OSError:
            return path
        found = matching(folders, name)
        return start + found[0].name if found else path

    async def _do(self, line: Line) -> Dataset | None:
        """Returns the dataset if the line opens one."""
        if line.command == "pwd":
            self._say(str(self.here))
            return None
        path = self._resolve(line.path or ("~" if line.command == "cd" else "."))
        folder = await in_background(partial(self.place.find, path))
        if folder is None:
            hint = "" if line.command else ". The commands are cd, ls and pwd"
            raise DatasetError(f"There is no folder {line.path}{hint}")
        if line.command == "ls":
            folders = await in_background(partial(self.place.folders, path))
            self._say(_columns(matching(folders, "")))
        elif line.command == "cd" or not folder.is_dataset:
            self._go(path)
        else:
            self._say(Text(f"Opening {path.name} ...", "dim"))
            try:
                dataset = await in_background(partial(self.place.open, path))
            except (DatasetError, OSError):
                raise
            except Exception as error:  # broken in a way that nobody has thought of
                raise DatasetError(f"It cannot be opened: {error!r}") from error
            self._go(path.parent)
            return dataset
        return None

    def action_leave(self) -> None:
        """Give up what is going on, then what is written, then leave."""
        if any(w.group == "lines" and not w.is_finished for w in self.workers):
            self.workers.cancel_group(self, "lines")
            self._say(Text("given up", "dim"))
        elif self.line.value:
            self._write("")
        else:
            self.exit()


def _option(folder: Folder) -> Option:
    return Option(_label(folder))


def _label(folder: Folder) -> Text:
    if folder.is_dataset:
        return Text.assemble(("● ", "green"), folder.name)
    return Text(f"  {folder.name}/", "dim")


def _columns(folders: Sequence[Folder]) -> RenderableType:
    if not folders:
        return Text("no folders", "dim")
    labels = [_label(folder) for folder in folders[:MOST]]
    if left := len(folders[MOST:]):
        labels.append(Text(f"  ... and {left} more", "dim"))
    return Columns(labels, padding=(0, 3), column_first=True)


def _reason(error: Exception) -> str:
    if isinstance(error, OSError) and error.strerror:
        return f"{error.strerror}: {error.filename}"
    return str(error)
