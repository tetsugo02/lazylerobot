"""The very first screen: on which computer is the dataset?"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal
from textual.widgets import Footer, Input, OptionList, Static
from textual.widgets.option_list import Option

from lazylerobot.tui.start import CSS, PathLine

THIS_COMPUTER = "This computer"
QUESTION = "On which computer is the dataset? Those that ssh knows are listed."


def fitting(hosts: Sequence[str], text: str) -> list[str]:
    """The computers whose name has this in it. Those that begin with it come first."""
    text = text.lower()
    found = [host for host in hosts if text in host.lower()]
    return sorted(found, key=lambda host: not host.lower().startswith(text))


class ChooseHost(App[str]):
    """Ends with a name for ssh, empty for this computer, or with None when the user has left."""

    TITLE = "lazylerobot"
    ENABLE_COMMAND_PALETTE = False
    CSS = CSS
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+q,ctrl+c", "quit", "Quit", show=False, priority=True)
    ]

    def __init__(self, hosts: Sequence[str], problem: str = "") -> None:
        super().__init__()
        self._hosts, self._problem = hosts, problem
        self.line = PathLine(compact=True, placeholder="write to find one, or user@host")
        self.choices = OptionList(id="choices", markup=False)
        self.choices.can_focus = False
        self._found: list[str] = []
        """The names in the list, from top to bottom."""
        self._listed_for: str | None = None

    def compose(self) -> ComposeResult:
        yield Static(Text(QUESTION, "dim"), id="said")
        if self._problem:
            yield Static(Text(self._problem, "red"), id="problem")
        with Horizontal(id="line"):
            yield Static("> ", id="prompt", markup=False)
            yield self.line
        yield self.choices
        yield Footer()

    def on_mount(self) -> None:
        self.line.focus()
        self._list()

    def on_input_changed(self, event: Input.Changed) -> None:
        self._list()

    def _list(self) -> None:
        text = self.line.value.strip()
        if text == self._listed_for:
            return
        self._listed_for = text
        self._found = fitting(self._hosts, text)
        labels = list(self._found)
        if THIS_COMPUTER.lower().startswith(text.lower()):
            self._found.insert(0, "")
            labels.insert(0, THIS_COMPUTER)
        if text and text not in self._found:  # ssh may know it all the same
            self._found.append(text)
            labels.append(f"connect to {text}")
        self.choices.clear_options()
        self.choices.add_options(Option(f"  {label}") for label in labels)
        self.choices.highlighted = 0

    def action_move(self, lines: int) -> None:
        self._list()
        at = self.choices.highlighted or 0
        self.choices.highlighted = (at + lines) % len(self._found)

    def action_complete(self) -> None:
        self._list()
        self.line.value = self._found[self.choices.highlighted or 0]
        self.line.cursor_position = len(self.line.value)
        self._list()

    def action_run(self) -> None:
        self._list()
        self.exit(self._found[self.choices.highlighted or 0])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.exit(self._found[event.option_index])

    def action_leave(self) -> None:
        """Take back what is written, or leave."""
        if self.line.value:
            self.line.value = ""
            self._list()
        else:
            self.exit()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return action != "go_back"  # there is nothing before this screen
