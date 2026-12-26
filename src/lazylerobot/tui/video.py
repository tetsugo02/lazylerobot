"""All cameras of the current frame, side by side or in rows, whichever is larger."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from lazylerobot.media import kitty
from lazylerobot.media.decoder import RGB, FrameSet, Size
from lazylerobot.media.kitty import Colours
from lazylerobot.media.terminal import Terminal

LABEL = Style.parse("bold #90a4ae")
ERROR = Style.parse("#e57373")


@dataclass(frozen=True)
class Box:
    """Where a camera's picture goes, in characters. Its label is on the row above."""

    key: str
    x: int
    y: int
    columns: int
    rows: int


def arrange(cameras: Sequence[tuple[str, Size]], area: Size, cell: Size) -> list[Box]:
    """Lay the pictures out in the number of rows that shows them largest."""
    width, height = area
    best: tuple[float, list[Box]] = (0.0, [])
    for lines in range(1, len(cameras) + 1):
        per_line = -(-len(cameras) // lines)
        groups = [cameras[i : i + per_line] for i in range(0, len(cameras), per_line)]
        room = height // len(groups) - 1
        if room < 1:
            continue
        boxes: list[Box] = []
        covered, y = 0.0, 1
        for group in groups:
            free = width - 2 * (len(group) - 1)
            shape = [(w / cell[0], h / cell[1]) for _, (w, h) in group]
            per_row = sum(w / h for w, h in shape)
            rows = min(room, int(free / per_row), kitty.MAX_CELLS)
            if rows < 1:
                break
            columns = [max(1, min(kitty.MAX_CELLS, round(w / h * rows))) for w, h in shape]
            x = max(0, (width - sum(columns) - 2 * (len(group) - 1)) // 2)
            for (key, _), count in zip(group, columns, strict=True):
                if x + count > width:
                    count = width - x
                if count < 1:
                    break
                boxes.append(Box(key, x, y, count, rows))
                covered += count * rows
                x += count + 2
            y += rows + 1
        if len(boxes) == len(cameras) and covered > best[0]:
            best = (covered, boxes)
    return best[1]


@lru_cache(maxsize=4096)
def _half_block(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Style:
    return Style(color=Color.from_rgb(*top), bgcolor=Color.from_rgb(*bottom))


STEPS = {Colours.EXACT: 0xF8, Colours.FINE: 0xF8, Colours.PALETTE: 0xF0}
"""Which bits of a colour are kept for blocks. Fewer colours let more neighbours share a
style, which is less to send."""


def half_blocks(picture: RGB, colours: Colours = Colours.EXACT) -> list[list[Segment]]:
    """A picture as text, two pixels to a character."""
    coarse = picture & STEPS[colours]
    lines = []
    for y in range(0, len(coarse) - 1, 2):
        pairs = np.concatenate([coarse[y], coarse[y + 1]], axis=1)
        changes = np.flatnonzero((pairs[1:] != pairs[:-1]).any(axis=1)) + 1
        begins = [0, *changes.tolist()]
        styles = pairs[begins].tolist()
        ends = [*begins[1:], len(pairs)]
        lines.append(
            [
                Segment("▀" * (end - begin), _half_block(tuple(pair[:3]), tuple(pair[3:])))
                for begin, end, pair in zip(begins, ends, styles, strict=True)
            ]
        )
    return lines


STYLE_BYTES = 42
"""What it takes to change both colours of a character."""

PLACEHOLDER_BYTES = 8
"""One of the characters that say where a picture is: itself, and marks for row and column."""


@dataclass(frozen=True)
class Painting:
    """A set of frames, ready to be shown."""

    frames: FrameSet
    encoded: Mapping[str, kitty.Encoded]
    blocks: Mapping[str, list[list[Segment]]]

    @property
    def is_sharp(self) -> bool:
        return self.frames.request.level is None

    @property
    def size(self) -> int:
        """About how many bytes there are to send."""
        lines = [line for picture in self.blocks.values() for line in picture]
        text = sum(STYLE_BYTES + 3 * len(segment.text) for line in lines for segment in line)
        cells = (self.frames.request.cells[key] for key in self.encoded)
        text += sum(PLACEHOLDER_BYTES * columns * rows for columns, rows in cells)
        # Through a terminal, three bytes become four characters.
        return text + sum(len(picture.data) * 4 // 3 for picture in self.encoded.values())

    def parts(self) -> list[Painting]:
        """One for each camera, so that something newer can be sent between them."""
        if len(self.encoded) < 2:
            return [self]
        return [replace(self, encoded={key: picture}) for key, picture in self.encoded.items()]


class VideoPanel(Widget):
    DEFAULT_CSS = "VideoPanel { height: 1fr; }"
    can_focus = False

    def __init__(self, terminal: Terminal, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.terminal = terminal
        self._cameras: Sequence[tuple[str, Size]] = ()
        self._boxes: dict[str, Box] = {}
        self._rows: dict[str, tuple[Size, list[list[Segment]]]] = {}
        """What is shown for each camera, and the columns and rows it was made for."""
        self._errors: Mapping[str, str] = {}
        self._ids: dict[str, list[int]] = {}

    class LaidOut(Message):
        """The pictures have other sizes now."""

    def on_resize(self) -> None:
        self.relayout()

    def set_cameras(self, cameras: Sequence[tuple[str, Size]]) -> None:
        self._cameras = cameras
        # Two ids for each camera: the next picture is sent while the last is on screen.
        self._ids = {
            key: random.sample(range(0x010000 * (n + 1), 0x010000 * (n + 2)), 2)
            for n, (key, _) in enumerate(cameras)
        }
        self.clear()
        self.relayout()

    def clear(self) -> None:
        self._rows, self._errors = {}, {}
        self.refresh()

    def fit(self, height: int) -> None:
        """Take as much of ``height`` rows as the pictures can fill."""
        boxes = arrange(self._cameras, (self.size.width, height), self.terminal.cell)
        self.styles.height = max((box.y + box.rows for box in boxes), default=1)

    def relayout(self) -> None:
        area = (self.size.width, self.size.height)
        self._boxes = {b.key: b for b in arrange(self._cameras, area, self.terminal.cell)}
        self.refresh()
        self.post_message(self.LaidOut())

    @property
    def boxes(self) -> dict[str, Box]:
        return self._boxes

    def sizes(self, scale: float) -> dict[str, Size]:
        """The size to decode each camera to; never larger than it was recorded."""
        recorded = dict(self._cameras)
        sizes = {}
        for key, box in self._boxes.items():
            if self.terminal.images == "blocks":
                sizes[key] = (box.columns, box.rows * 2)
                continue
            width, height = recorded[key]
            shown = max(
                box.columns * self.terminal.cell[0] / width,
                box.rows * self.terminal.cell[1] / height,
            )
            factor = min(1.0, shown) * scale
            sizes[key] = (max(16, round(width * factor)), max(16, round(height * factor)))
        return sizes

    def cells(self) -> dict[str, Size]:
        return {key: (box.columns, box.rows) for key, box in self._boxes.items()}

    def paint(self, frames: FrameSet) -> Painting:
        """Prepare pictures for showing. Slow, and safe to call from another thread."""
        if self.terminal.images == "blocks":
            colours = frames.request.colours
            blocks = {key: half_blocks(p, colours) for key, p in frames.pictures.items()}
            return Painting(frames, {}, blocks)
        transfer, colours = self.terminal.transfer, frames.request.colours
        encoded = {k: kitty.encode(p, transfer, colours) for k, p in frames.pictures.items()}
        return Painting(frames, encoded, {})

    def show(self, painting: Painting) -> str:
        """Show a painting; returns what has to be sent to the terminal before that."""
        codes, cells = "", painting.frames.request.cells
        for key, blocks in painting.blocks.items():
            self._rows[key] = (cells[key], blocks)
        for key, picture in painting.encoded.items():
            (columns, rows), ids = cells[key], self._ids.get(key)
            if ids is None:
                continue
            ids.reverse()
            codes += kitty.show(ids[0], picture, columns, rows)
            style = Style(color=Color.from_rgb(*kitty.colour(ids[0])))
            self._rows[key] = (
                (columns, rows),
                [[Segment(kitty.placeholders(row, columns), style)] for row in range(rows)],
            )
        for key in painting.frames.errors:
            self._rows.pop(key, None)
        self._errors = painting.frames.errors
        self.refresh()
        return kitty.through_tmux(codes) if self.terminal.tmux and codes else codes

    def forget(self) -> str:
        """What frees the pictures the terminal still keeps."""
        if self.terminal.images == "blocks":
            return ""
        codes = "".join(kitty.delete(i) for ids in self._ids.values() for i in ids)
        return kitty.through_tmux(codes) if self.terminal.tmux else codes

    def render_line(self, y: int) -> Strip:
        width = self.size.width
        cells: list[Segment] = []
        x = 0
        for key, box in self._boxes.items():
            row = y - box.y
            if not -1 <= row < box.rows:
                continue
            cells.append(Segment(" " * (box.x - x)))
            x = box.x + box.columns
            if row == -1:
                name = key.removeprefix("observation.images.").removeprefix("observation.")
                cells.append(Segment(name[: box.columns].ljust(box.columns), LABEL))
                continue
            shown = self._rows.get(key)
            if shown is not None and shown[0] == (box.columns, box.rows):
                cells.extend(shown[1][row])
                continue
            text = self._errors.get(key, "") if row == 0 else ""
            cells.append(Segment(text[: box.columns].ljust(box.columns), ERROR))
        cells.append(Segment(" " * max(0, width - x)))
        return Strip(cells, max(width, x)).apply_style(self.rich_style)


def camera_size(shape: Sequence[int]) -> Size:
    """Width and height from a feature's shape, whichever side the channels are on."""
    if len(shape) != 3:
        return (640, 480)
    height, width = (shape[1], shape[2]) if shape[0] <= 4 < shape[2] else (shape[0], shape[1])
    return int(np.clip(width, 1, None)), int(np.clip(height, 1, None))
