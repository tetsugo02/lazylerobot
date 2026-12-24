"""The questions the program asks. Their screens are see-through: pictures stay visible."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, SelectionList, Static
from textual.widgets.option_list import Option

from lazylerobot.dataset.reader import Channel

STYLE = """
{name} {{ align: center middle; background: transparent; }}
{name} > Vertical {{
    width: 76; max-width: 95%; height: auto; max-height: 90%;
    padding: 1 2; background: $surface; border: round $accent;
}}
{name} Static {{ height: auto; }}
{name} OptionList, {name} SelectionList {{ height: auto; max-height: 16; margin-top: 1; }}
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
    """Shown while saving; it cannot be closed by hand."""

    DEFAULT_CSS = STYLE.format(name="ProgressDialog")

    def __init__(self, target: Path) -> None:
        super().__init__()
        self._lines = [f"Saving to {target}", ""]

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("\n".join(self._lines), markup=False)

    def add(self, line: str) -> None:
        self._lines.append(f"• {line}")
        self.query_one(Static).update("\n".join(self._lines))
