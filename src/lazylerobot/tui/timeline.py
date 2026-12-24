"""Widgets laid out along an episode's time: the curves and the scrub bar."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
import numpy.typing as npt
from rich.segment import Segment
from rich.style import Style
from textual import events
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from lazylerobot.dataset.reader import FloatArray

Handle = Literal["playhead", "start", "end"]

COLOURS = ("#4fc3f7", "#ffb74d", "#aed581", "#f06292", "#ba68c8", "#fff176", "#4db6ac", "#e57373")
PLAYHEAD = Style.parse("bold #ffffff")
PLAYHEAD_LINE = Style.parse("#ffffff on #37474f")
KEPT = Style.parse("#26a69a")
HANDLE = Style.parse("bold #ffca28")
CUT = Style.parse("#5f6368")
TRACK = Style.parse("#78909c")

_DOTS = np.array([[0x01, 0x08], [0x02, 0x10], [0x04, 0x20], [0x40, 0x80]])


@dataclass(frozen=True)
class Scale:
    """Maps frames to columns and back."""

    frames: int
    columns: int

    def column(self, frame: int) -> int:
        return min(self.columns - 1, int((frame + 0.5) / self.frames * self.columns))

    def frame(self, x: float) -> int:
        """The frame at a position; anything outside is the nearest end."""
        # The end columns stand for the end frames, so that both can be reached.
        if x < 1:
            return 0
        if x >= self.columns - 1:
            return self.frames - 1
        return max(0, min(self.frames - 1, int(x / self.columns * self.frames)))


class TimelineWidget(Widget):
    """Follows the pointer from press to release, also when it leaves the widget."""

    can_focus = False

    @dataclass
    class Moved(Message):
        """A handle is at another frame. ``done`` when the button was released."""

        handle: Handle
        frame: int
        done: bool

    @dataclass
    class Stepped(Message):
        """The wheel was turned."""

        frames: int

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.frames = 1
        self.playhead = 0
        self.kept = (0, 1)
        self.deleted = False
        self._dragged: Handle | None = None

    @property
    def scale(self) -> Scale:
        return Scale(self.frames, max(1, self.size.width))

    def show(self, frames: int, playhead: int, kept: tuple[int, int], deleted: bool) -> None:
        state = (frames, playhead, kept, deleted)
        if state != (self.frames, self.playhead, self.kept, self.deleted):
            self.frames, self.playhead, self.kept, self.deleted = state
            self.refresh()

    def handle_at(self, x: float, y: float) -> Handle:
        return "playhead"

    def is_kept(self, column: int) -> bool:
        first, last = self.scale.column(self.kept[0]), self.scale.column(self.kept[1] - 1)
        return first <= column <= last and not self.deleted

    def _move(self, event: events.MouseEvent, done: bool) -> None:
        if self._dragged is not None:
            frame = self.scale.frame(event.pointer_x)
            self.post_message(self.Moved(self._dragged, frame, done))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button != 1:
            return
        event.stop()
        self._dragged = self.handle_at(event.pointer_x, event.pointer_y)
        self.capture_mouse()
        if self._dragged == "playhead":
            self._move(event, done=False)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        self._move(event, done=False)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._dragged is None:
            return
        self._move(event, done=True)
        self._dragged = None
        self.release_mouse()

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        event.stop()
        self.post_message(self.Stepped(1))

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        event.stop()
        self.post_message(self.Stepped(-1))


class ScrubBar(TimelineWidget):
    """Two rows: the playhead above, the kept range with its two ends below."""

    DEFAULT_CSS = "ScrubBar { height: 2; }"
    REACH = 1.5
    """Columns around an end of the range within which it is grabbed."""

    def handle_at(self, x: float, y: float) -> Handle:
        if y < 1:
            return "playhead"
        start = abs(x - 0.5 - self.scale.column(self.kept[0]))
        end = abs(x - 0.5 - self.scale.column(self.kept[1] - 1))
        if min(start, end) > self.REACH:
            return "playhead"
        return "start" if start <= end else "end"

    def render_line(self, y: int) -> Strip:
        width, scale = self.size.width, self.scale
        if width < 1 or y > 1:
            return Strip.blank(width)
        first, last = scale.column(self.kept[0]), scale.column(self.kept[1] - 1)
        cells: list[Segment] = []
        for column in range(width):
            kept = self.is_kept(column)
            if y == 0:
                here = column == scale.column(self.playhead)
                cells.append(
                    Segment("●", PLAYHEAD) if here else Segment("─", TRACK if kept else CUT)
                )
            elif column in (first, last) and not self.deleted:
                cells.append(Segment("┃", HANDLE))
            else:
                cells.append(Segment("━", KEPT) if kept else Segment("░", CUT))
        return Strip(cells, width).simplify().apply_style(self.rich_style)


@dataclass(frozen=True)
class Curve:
    label: str
    values: FloatArray
    low: float
    high: float


def _draw(
    values: FloatArray, low: float, high: float, width: int, height: int
) -> npt.NDArray[np.bool_]:
    """A curve as dots, two to a column and four to a row."""
    across, down = width * 2, height * 4
    grid = np.zeros((down, across), dtype=bool)
    span = high - low if high > low else 1.0
    level = np.nan_to_num((values - low) / span, nan=0.0)
    dots = np.rint((1 - np.clip(level, 0, 1)) * (down - 1)).astype(int)
    edges = np.linspace(0, len(values), across + 1)
    previous: int | None = None
    for x in range(across):
        begin = min(int(edges[x]), len(values) - 1)
        part = dots[begin : max(begin + 1, int(edges[x + 1]))]
        top, bottom = int(part.min()), int(part.max())
        if previous is not None:  # join up with the column before
            top, bottom = min(top, previous), max(bottom, previous)
        grid[top : bottom + 1, x] = True
        previous = int(part[-1])
    return grid


class CurvePanel(TimelineWidget):
    """Curves over the whole episode, with a legend of the values at the playhead."""

    DEFAULT_CSS = "CurvePanel { height: 1fr; min-height: 4; }"

    def __init__(self, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self._curves: Sequence[Curve] = ()
        self._cells: tuple[tuple[int, int], npt.NDArray[np.int64], npt.NDArray[np.int64]] | None = (
            None
        )
        self._styles = [Style.parse(colour) for colour in COLOURS]

    def set_curves(self, curves: Sequence[Curve]) -> None:
        self._curves, self._cells = curves, None
        self.refresh()

    def _draw_cells(
        self, width: int, height: int
    ) -> tuple[npt.NDArray[np.int64], npt.NDArray[np.int64]]:
        if self._cells is None or self._cells[0] != (width, height):
            codes = np.zeros((height, width), dtype=int)
            owner = np.zeros((height, width), dtype=int)
            for number, curve in enumerate(self._curves):
                grid = _draw(curve.values, curve.low, curve.high, width, height)
                dots = grid.reshape(height, 4, width, 2).transpose(0, 2, 1, 3)
                code = (dots * _DOTS).sum(axis=(2, 3))
                codes |= code
                owner[code > 0] = number
            self._cells = ((width, height), codes, owner)
        return self._cells[1], self._cells[2]

    def _legend(self, width: int) -> Strip:
        parts = []
        for number, curve in enumerate(self._curves):
            value = curve.values[min(self.playhead, len(curve.values) - 1)]
            style = self._styles[number % len(self._styles)]
            parts.append(Segment(f"━ {curve.label} {value:.4g}   ", style))
        if not parts:
            parts = [Segment("no curves chosen: press c", CUT)]
        return Strip(parts).adjust_cell_length(width).simplify().apply_style(self.rich_style)

    def render_line(self, y: int) -> Strip:
        width, height = self.size.width, self.size.height - 1
        if width < 1 or height < 1:
            return Strip.blank(width)
        if y == 0:
            return self._legend(width)
        codes, owner = self._draw_cells(width, height)
        if y > height:
            return Strip.blank(width)
        here = self.scale.column(self.playhead)
        cells = []
        for column in range(width):
            code = int(codes[y - 1, column])
            text = chr(0x2800 + code) if code else " "
            style = self._styles[int(owner[y - 1, column]) % len(self._styles)]
            if not self.is_kept(column):
                style = CUT
            if column == here:
                text, style = (text, PLAYHEAD_LINE) if code else ("│", PLAYHEAD_LINE)
            cells.append(Segment(text, style))
        return Strip(cells, width).simplify().apply_style(self.rich_style)
