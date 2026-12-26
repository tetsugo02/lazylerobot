"""The questions the program asks. Their screens are see-through: pictures stay visible."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable, Sequence
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, SelectionList, Static
from textual.widgets.option_list import Option

from lazylerobot.dataset.reader import Channel

NUMBER = re.compile(r"[\d.]+")

STYLE = """
{name} {{ align: center middle; background: transparent; }}
{name} > Vertical {{
    width: 76; max-width: 95%; height: auto; max-height: 90%;
    padding: 1 2; background: $surface; border: round $accent; overflow-y: auto;
}}
{name} Static {{ height: auto; }}
{name} OptionList, {name} SelectionList {{ height: auto; max-height: 16; margin-top: 1; }}
{name} .selection-list--button {{ color: $panel; background: $panel; }}
{name} .selection-list--button-highlighted {{ color: $panel; background: $panel; }}
{name} Checkbox > .toggle--button {{ color: $panel; background: $panel; }}
{name} Checkbox.-on > .toggle--button {{ color: $text-success; }}
{name} Input {{ margin-top: 1; }}
{name} Horizontal {{ height: auto; margin-top: 1; align-horizontal: right; }}
{name} Button {{ margin-left: 2; }}
"""


class ConfirmDialog(ModalScreen[bool]):
    DEFAULT_CSS = STYLE.format(name="ConfirmDialog")
    BINDINGS: ClassVar[list[BindingType]] = [
        ("escape,n", "answer(False)", "No"),
        ("y", "answer(True)", "Yes"),
    ]

    def __init__(self, text: str, yes: str) -> None:
        super().__init__()
        self._text, self._yes = text, yes

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._text, markup=False)
            with Horizontal():
                yield Button("Cancel (n)", id="no")
                yield Button(f"{self._yes} (y)", id="yes", variant="warning")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")

    def action_answer(self, answer: bool) -> None:
        self.dismiss(answer)


class TextDialog(ModalScreen[str | None]):
    """One line of text, with earlier answers to choose from."""

    DEFAULT_CSS = STYLE.format(name="TextDialog")
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    def __init__(self, title: str, value: str, choices: Iterable[str] = ()) -> None:
        super().__init__()
        self._title, self._value, self._choices = title, value, list(choices)

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._title, markup=False)
            yield Input(self._value)
            if self._choices:
                yield OptionList(*(Option(choice) for choice in self._choices), markup=False)

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.value.strip():
            self.dismiss(event.value.strip())

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self._choices[event.option_index])

    def action_cancel(self) -> None:
        self.dismiss(None)


class ChannelDialog(ModalScreen[list[Channel] | None]):
    DEFAULT_CSS = STYLE.format(name="ChannelDialog")
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("enter", "close", "Done", priority=True),  # the list would toggle with it
        ("escape,c", "close", "Done"),
        ("a", "toggle_all", "All / none"),
    ]

    def __init__(self, channels: Sequence[Channel], chosen: Sequence[Channel]) -> None:
        super().__init__()
        self._channels, self._chosen = channels, chosen

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Curves to show\nspace: choose   a: all / none   enter: done")
            yield SelectionList[int](
                *((c.label, n, c in self._chosen) for n, c in enumerate(self._channels))
            )

    def action_toggle_all(self) -> None:
        """Choose everything, or nothing when everything is chosen already."""
        choices = self.query_one(SelectionList)
        if len(choices.selected) == len(self._channels):
            choices.deselect_all()
        else:
            choices.select_all()

    def action_close(self) -> None:
        chosen = set(self.query_one(SelectionList).selected)
        self.dismiss([c for n, c in enumerate(self._channels) if n in chosen])


class MessageDialog(ModalScreen[None]):
    DEFAULT_CSS = STYLE.format(name="MessageDialog")
    BINDINGS: ClassVar[list[BindingType]] = [("escape,enter,q,question_mark", "close", "Close")]

    def __init__(self, text: str) -> None:
        super().__init__()
        self._text = text

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._text, markup=False)
            with Horizontal():
                yield Button("Close", variant="primary")

    def on_button_pressed(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class ProgressDialog(ModalScreen[None]):
    """Shown while something runs, with the seconds each step has taken."""

    DEFAULT_CSS = STYLE.format(name="ProgressDialog")
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    def __init__(self, title: str, cancel: Callable[[], bool]) -> None:
        super().__init__()
        self._title, self._cancel = title, cancel
        self._steps: list[tuple[str, float]] = []
        self._note = "esc: cancel"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self._text(), markup=False)

    def on_mount(self) -> None:
        self.set_interval(1.0, self._show)

    def _text(self) -> str:
        lines = [self._title, ""]
        ends = [*(began for _, began in self._steps[1:]), time.monotonic()]
        for (step, began), end in zip(self._steps, ends, strict=False):
            lines.append(f"• {step}  {end - began:.0f}s")
        return "\n".join([*lines, "", self._note])

    def _show(self) -> None:
        for shown in self.query(Static):  # there is none before the dialog is on screen
            shown.update(self._text())

    def add(self, step: str) -> None:
        began = time.monotonic()
        if self._steps and NUMBER.sub("", self._steps[-1][0]) == NUMBER.sub("", step):
            began = self._steps.pop()[1]  # it is the same one, which says how far it is
        self._steps.append((step, began))
        self._show()

    def action_cancel(self) -> None:
        self._note = "cancelling ..." if self._cancel() else "too late to cancel: finishing"
        self._show()
