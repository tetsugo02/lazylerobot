"""The line at the bottom in which a filter is written, and which shows the one in use."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.suggester import Suggester
from textual.widgets import Input, Static

from lazylerobot.edit.filter import (
    COLUMNS,
    EpisodeTable,
    FilterError,
    complete,
    without_where,
)

HINT = f"columns: {' '.join(COLUMNS)}   → completes a name"


class _Names(Suggester):
    def __init__(self) -> None:
        super().__init__(case_sensitive=True)

    async def get_suggestion(self, value: str) -> str | None:
        return complete(value)


class FilterBar(Vertical):
    DEFAULT_CSS = """
    FilterBar { height: auto; display: none; padding: 0 1; background: $surface; }
    FilterBar.used, FilterBar.edited { display: block; }
    FilterBar Horizontal { height: 1; }
    FilterBar #where { width: 6; color: $accent; text-style: bold; }
    FilterBar Input { width: 1fr; background: $surface; }
    FilterBar #found { width: auto; max-width: 50%; margin-left: 2; }
    FilterBar #found.wrong { color: $text-error; }
    FilterBar #hint { height: 1; color: $text-muted; display: none; }
    FilterBar.edited #hint { display: block; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "leave", "Cancel")]

    @dataclass
    class Applied(Message):
        condition: str
        episodes: list[int]

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self._input = Input(compact=True, suggester=_Names(), placeholder="seconds < 5")
        self._input.can_focus = False
        self._found = Static(id="found", markup=False)
        self._make_table: Callable[[], EpisodeTable] | None = None
        self._table: EpisodeTable | None = None
        self._total = 0
        self._used = ("", "")
        """The filter in use and what it has found, for when a new one is given up."""

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Static("WHERE", id="where")
            yield self._input
            yield self._found
        yield Static(HINT, id="hint", markup=False)

    def edit(self, make_table: Callable[[], EpisodeTable], total: int) -> None:
        """Let the user write. What was written last is there, to be changed or replaced."""
        self._make_table, self._table, self._total = make_table, make_table(), total
        self.add_class("edited")
        self._input.can_focus = True
        self._input.focus()
        self._try()

    def show(self, condition: str, found: int, total: int) -> None:
        """Show the filter in use. An empty one hides the line."""
        self._used = (condition, _count(found, total) if condition else "")
        if condition:
            self._input.value = condition
        self._rest()

    def _rest(self) -> None:
        condition, found = self._used
        self._table = None
        self.set_class(bool(condition), "used")
        self.remove_class("edited")
        self._say(found)
        if self._input.has_focus:
            self.screen.set_focus(None)
        self._input.can_focus = False

    def _say(self, text: str, wrong: bool = False) -> None:
        self._found.update(text)
        self._found.set_class(wrong, "wrong")

    def _try(self) -> list[int] | None:
        """The episodes for what is written so far. None when it cannot be read."""
        if self._table is None:
            return None
        try:
            episodes = self._table.where(self._input.value)
        except FilterError as error:
            self._say(str(error), wrong=True)
            return None
        self._say(_count(len(episodes), self._total))
        return episodes

    def on_input_changed(self, event: Input.Changed) -> None:
        event.stop()
        self._try()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        if self._make_table is None:
            return
        self._table = self._make_table()  # something may have been marked with the mouse since
        episodes = self._try()
        if episodes:
            self.post_message(self.Applied(without_where(self._input.value), episodes))
        elif episodes is not None:
            self._say("no episode fits: nothing to show", wrong=True)

    def action_leave(self) -> None:
        if self._used[0]:
            self._input.value = self._used[0]
        self._rest()


def _count(found: int, total: int) -> str:
    return f"{found} of {total} episodes"
