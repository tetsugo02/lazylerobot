"""The program's one screen: episodes, cameras, curves and the scrub bar."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import ClassVar

import numpy as np
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.timer import Timer
from textual.widgets import Footer, OptionList, Static
from textual.widgets.option_list import Option

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Channel, Dataset, DatasetError, FloatArray
from lazylerobot.edit import save as saving
from lazylerobot.edit.filter import EpisodeTable
from lazylerobot.edit.operations import Merge, Operation, Split, episode_ranges
from lazylerobot.edit.session import SIDES, EditSession, EpisodeEdit, Flags, Side
from lazylerobot.edit.surroundings import LOG, Surroundings, look_around
from lazylerobot.edit.upload import Upload, UploadTask
from lazylerobot.edit.worker import INSTALL
from lazylerobot.media.decoder import Decoder, FrameRequest, FrameSet
from lazylerobot.media.kitty import through_tmux
from lazylerobot.media.pacing import SHARP, Pacer
from lazylerobot.media.terminal import Terminal
from lazylerobot.plugins import labels_of
from lazylerobot.remote.files import RemotePath, address_of, connection_of
from lazylerobot.remote.place import open_dataset
from lazylerobot.tui.background import in_background
from lazylerobot.tui.dialogs import (
    ChannelDialog,
    ConfirmDialog,
    MessageDialog,
    ProgressDialog,
    TextDialog,
)
from lazylerobot.tui.filterbar import FilterBar
from lazylerobot.tui.timeline import Curve, CurvePanel, ScrubBar, TimelineWidget
from lazylerobot.tui.tools import (
    DIALOGS,
    CutDialog,
    SplitDialog,
    TasksDialog,
    ToolMenu,
    UploadDialog,
    describe,
    download_note,
    megabytes,
    tools_for,
)
from lazylerobot.tui.video import Painting, VideoPanel, camera_size

HELP = """\
space          play / pause          i  o     trim before / after here
, .   ← →      one frame             x        undo all trimming
shift ← →      ten frames            d        mark for deletion
home end       ends of the kept part t        change the task
↑ ↓   k j      other episode         u        undo
b  e           bad start / end       I  O     trim many episodes
n  N           next / previous flag  T        task of many episodes
/              filter episodes       D        mark all that are shown
c              choose curves         m        merge, split and more
ctrl+s  w      save, save as

Drag with the mouse
  curves, upper line of the bar   move through the episode
  yellow ends of the lower line   trim the start or the end
  wheel                           one frame

Nothing is written to the dataset until you save. When you quit,
unsaved marks are remembered."""

ASK_TERMINAL = "\x1b[6n"
"""Where is the cursor? Every terminal answers that, once it has read what was sent before.
Textual reports the answer as CursorPosition."""

SETTLE = 0.15
"""Seconds without movement after which the picture is sent at full resolution. It is more
when that takes long, since whatever comes next has to wait for it."""
LONGEST_SETTLE = 0.5


NO_CURVES = "the curves cannot be read"

FLAG = "bold magenta"
LABEL = "bold cyan"

OTHER_ROWS = 3
"""Rows of the status line and the scrub bar."""


class LazyLeRobot(App[None]):
    TITLE = "lazylerobot"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #sidebar { width: 30; border-right: solid $panel; }
    #episodes {
        height: 1fr; border: none; padding: 0; background: $background;
        text-wrap: nowrap; text-overflow: ellipsis;
    }
    #dataset { height: auto; padding: 0 1; color: $text-muted; }
    #main { padding: 0 1; }
    #status { height: 1; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("space", "play", "Play"),
        Binding("comma,left", "step(-1)", "Frame -", show=False),
        Binding("full_stop,right", "step(1)", "Frame +", show=False),
        Binding("shift+left,less_than_sign", "step(-10)", "Frame -10", show=False),
        Binding("shift+right,greater_than_sign", "step(10)", "Frame +10", show=False),
        Binding("home", "jump(0)", "Start", show=False),
        Binding("end", "jump(1)", "End", show=False),
        Binding("up,k", "episode(-1)", "Previous", show=False, priority=False),
        Binding("down,j", "episode(1)", "Next", show=False, priority=False),
        Binding("i", "cut('start')", "Trim start"),
        Binding("o", "cut('end')", "Trim end"),
        Binding("x", "keep_all", "Untrim"),
        Binding("d", "delete", "Delete"),
        Binding("D", "delete_shown", "Delete all shown", show=False),
        Binding("slash", "filter", "Filter", show=False),
        Binding("escape", "clear_filter", "Show all", show=False),
        Binding("b", "flag('start')", "Bad start", show=False),
        Binding("e", "flag('end')", "Bad end", show=False),
        Binding("n", "next_flag(1)", "Next flag", show=False),
        Binding("N", "next_flag(-1)", "Previous flag", show=False),
        Binding("I", "cut_many('start')", "Trim many starts", show=False),
        Binding("O", "cut_many('end')", "Trim many ends", show=False),
        Binding("t", "task", "Task"),
        Binding("T", "tasks", "Tasks", show=False),
        Binding("c", "channels", "Curves"),
        Binding("u", "undo", "Undo"),
        Binding("ctrl+s", "save", "Save"),
        Binding("w", "save_as", "Save as"),
        Binding("m", "tools", "Tools"),
        Binding("question_mark", "help", "Help"),
        Binding("q", "go_back", "Back"),  # to where the dataset was chosen, if it was
        Binding("q", "leave", "Quit"),
        Binding("ctrl+q,ctrl+c", "leave", "Quit", show=False, priority=True),
    ]

    @dataclass
    class Decoded(Message):
        dataset: Dataset
        painting: Painting

    def __init__(self, dataset: Dataset, terminal: Terminal, can_go_back: bool = False) -> None:
        super().__init__()
        self.dataset, self.terminal = dataset, terminal
        self.can_go_back = can_go_back
        """Whether there is a screen before this one, on which another dataset can be opened."""
        self.went_back = False
        """Whether the user has left for that screen, and not to quit."""
        self.video = VideoPanel(terminal, id="video")
        self.curves, self.bar = CurvePanel(id="curves"), ScrubBar(id="bar")
        self.status = Static(id="status")
        self.overview = Static(id="dataset", markup=False)
        self.episodes = OptionList(id="episodes")
        self.episodes.can_focus = False
        self.filter_bar = FilterBar(id="filter")
        self.condition = ""
        """The filter in use; empty when all episodes are shown."""
        self.shown: list[int] = []
        """The numbers of the episodes in the list, from top to bottom. A line of the list
        says nothing about the number of its episode: always go through this."""
        self._places: dict[int, int] = {}
        """The other way round: at which line an episode is, if it is shown."""
        self._labels: dict[int, str] = {}
        self.main = Vertical(id="main")
        self.session = self._session()
        self.episode = 0
        self.frame = 0
        self.chosen: list[Channel] = dataset.default_channels()
        self.playing = False
        self.shown_frames = 0
        """How many pictures have been shown, for measuring."""
        self.forget_pictures = ""
        """What frees the terminal's memory; to be written after the program has ended."""
        self._play_from = (0.0, 0)
        self._resume = False
        self._before_drag: EpisodeEdit | None = None
        self._decoder: Decoder | None = None
        self._pacer = Pacer(terminal.remote, terminal.asks)
        self._waiting: list[Painting] = []
        self._send_timer: Timer | None = None
        self._sharp_size = 0
        """How much there was to send for the last picture at full resolution."""
        self._started = 0.0
        self._task_running: saving.SaveTask | UploadTask | None = None
        self._pinged: float | None = None
        self._moved = 0.0
        self._sharp = True
        """Whether the last request was for full resolution."""
        self._around: Surroundings | None = None
        """What another computer has said about itself."""

    def _session(self) -> EditSession:
        lengths = [episode.length for episode in self.dataset.episodes]
        return EditSession.for_dataset(self.dataset.root, lengths, self.dataset.fingerprint())

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="sidebar"):
                yield self.overview
                yield self.episodes
            with self.main:
                yield self.video
                yield self.status
                yield self.curves
                yield self.bar
        yield self.filter_bar
        yield Footer()

    def on_mount(self) -> None:
        self._started = time.monotonic()
        self._load_dataset()
        self.call_after_refresh(self._resized)
        self.call_after_refresh(self._measure)
        self.set_interval(1 / min(30.0, self.dataset.fps), self._tick)

    def on_unmount(self) -> None:
        if self._task_running is not None:
            self._task_running.cancel()
        self.forget_pictures = self.video.forget()
        if self._decoder is not None:
            self._decoder.stop()

    # --- what is shown

    @property
    def host(self) -> str:
        """What messages call the place that has the dataset; empty for this computer."""
        root = self.dataset.root
        return root.files.host if isinstance(root, RemotePath) else ""

    @property
    def edit(self) -> EpisodeEdit:
        return self.session.get(self.episode)

    @property
    def length(self) -> int:
        return self.dataset.episodes[self.episode].length

    def _load_dataset(self, shown: list[int] | None = None) -> None:
        """Show the dataset, and only ``shown`` of its episodes if a filter is in use."""
        if self._decoder is not None:
            self._decoder.stop()
        dataset, video = self.dataset, self.video
        self._decoder = Decoder(dataset, partial(self._deliver, dataset))
        video.set_cameras([(k, camera_size(dataset.features[k].shape)) for k in dataset.cameras])
        self.call_after_refresh(self._resized)
        try:
            self._labels = labels_of(dataset.root)
        except (OSError, ValueError) as error:  # the dataset itself is not to blame
            self._labels = {}
            self.notify(f"The labels cannot be read: {error}", severity="warning")
        self.episode = min(self.episode, len(dataset.episodes) - 1)
        if self.condition and shown:
            self._show_only(self.condition, shown)
        else:
            self._show_only("", list(range(len(dataset.episodes))))

    # --- which episodes are shown

    def _table(self) -> EpisodeTable:
        return EpisodeTable(self.dataset, self.session, self._labels)

    def _show_only(self, condition: str, episodes: list[int]) -> None:
        """Put these episodes into the list, and go to one of them."""
        self.condition, self.shown = condition, episodes
        self._places = {index: place for place, index in enumerate(episodes)}
        self.episodes.clear_options()
        self.episodes.add_options([Option(self._episode_line(index)) for index in episodes])
        dataset, total = self.dataset, len(self.dataset.episodes)
        self.overview.update(
            f"{dataset.name}\n"
            + (f"on {self.host}\n" if self.host else "")
            + (
                f"{len(episodes)} of {total} episodes"
                if condition
                else f"{total} episodes · {dataset.total_frames} frames"
            )
        )
        self.filter_bar.show(condition, len(episodes), total)
        self.show_episode(self.episode if self.episode in self._places else episodes[0])

    def action_filter(self) -> None:
        self._pause()
        self.filter_bar.edit(self._table, len(self.dataset.episodes))

    def on_filter_bar_applied(self, message: FilterBar.Applied) -> None:
        self._show_only(message.condition, message.episodes)

    def action_clear_filter(self) -> None:
        if self.filter_bar.has_class("edited"):  # something else has been clicked since
            self.filter_bar.action_leave()
        elif self.condition:
            self._show_only("", list(range(len(self.dataset.episodes))))

    def _episode_line(self, index: int) -> Text:
        episode, edit = self.dataset.episodes[index], self.session.get(index)
        start, end = edit.kept(episode.length)
        mark = "✗" if edit.deleted else "✂" if edit.is_trimmed(episode.length) else " "
        if mark == " " and edit.task is not None:
            mark = "✎"
        line = Text(no_wrap=True, overflow="ellipsis")
        flags = self.session.flags_of(index)
        letters = ("b" if "start" in flags else " ") + ("e" if "end" in flags else " ")
        line.append(f"{index:>4} {mark} ", "bold")
        line.append(letters)
        line.append(f"{(end - start) / self.dataset.fps:5.1f}s  ")
        line.append(edit.task or episode.task, "dim")
        if edit.deleted:
            line.stylize("strike red")
        elif not edit.is_empty:
            line.stylize("yellow")
        line.stylize(FLAG, 7, 9)
        return line

    def show_episode(self, index: int) -> None:
        self._pause()
        self.episode, self.frame = index, 0
        self.frame = self.session.kept(index)[0]
        self.episodes.highlighted = self._places.get(index)
        # The last picture stays until the new one is there.
        self._load_curves()
        self._refresh_position()
        self._request(sharp=False)

    def _load_curves(self) -> None:
        if self.host:
            # Those of the last episode would be wrong.
            self.curves.set_curves([], "getting the curves ...")
            self._fetch_curves()
            return
        episode = self.dataset.episodes[self.episode]
        try:
            columns = self.dataset.read_columns(episode, [c.feature for c in self.chosen])
        except (DatasetError, OSError) as error:
            self.notify(str(error), severity="error")
            self.curves.set_curves([], NO_CURVES)
        else:
            self._show_curves(columns)

    @work(exclusive=True, group="curves")
    async def _fetch_curves(self) -> None:
        """Those of an episode that is not on this computer, unless it is only passed by."""
        await asyncio.sleep(SETTLE)
        dataset, episode = self.dataset, self.dataset.episodes[self.episode]
        keys = [channel.feature for channel in self.chosen]
        try:
            columns = await in_background(partial(dataset.read_columns, episode, keys))
        except (DatasetError, OSError) as error:
            self.notify(str(error), severity="error")
            self.curves.set_curves([], NO_CURVES)
        else:
            self._show_curves(columns)

    def _show_curves(self, columns: Mapping[str, FloatArray]) -> None:
        curves = []
        for channel in self.chosen:
            values = columns[channel.feature][:, channel.dim]
            curves.append(Curve(channel.label, values, *self._curve_range(channel, values)))
        self.curves.set_curves(curves)

    def _curve_range(self, channel: Channel, values: FloatArray) -> tuple[float, float]:
        """The episode's own range, but not so narrow that mere noise fills the panel."""
        if np.isnan(values).all():
            return 0.0, 1.0
        low, high = float(np.nanmin(values)), float(np.nanmax(values))
        whole = self.dataset.value_range(channel)
        if whole is not None:
            missing = (whole[1] - whole[0]) * 0.1 - (high - low)
            if missing > 0:
                low, high = low - missing / 2, high + missing / 2
        return low, high

    def _refresh_position(self) -> None:
        start, end = self.session.kept(self.episode)
        for widget in (self.curves, self.bar):
            widget.show(self.length, self.frame, (start, end), self.edit.deleted)
        fps = self.dataset.fps
        status = Text(no_wrap=True, overflow="ellipsis")
        status.append("▶  " if self.playing else "❚❚ ", "bold")
        status.append(f"episode {self.episode}  ", "bold")
        status.append(f"frame {self.frame} / {self.length - 1}  {self.frame / fps:.2f}s   ")
        if self.edit.deleted:
            status.append("marked for deletion   ", "bold red")
        elif self.edit.is_trimmed(self.length):
            seconds = (end - start) / fps
            status.append(
                f"keeps {start}-{end - 1} ({end - start} frames, {seconds:.2f}s)   ", "yellow"
            )
        flags = self.session.flags_of(self.episode)
        if flags:
            sides = " and ".join(f"bad {side}" for side in SIDES if side in flags)
            status.append(f"{sides}   ", FLAG)
        if label := self._labels.get(self.episode):
            status.append(f"{label}   ", LABEL)
        if self.episode not in self._places:
            status.append("hidden by the filter   ", "dim")
        status.append(self.edit.task or self.dataset.episodes[self.episode].task, "italic")
        self.status.update(status, layout=False)  # it is always one line

    def _refresh_edits(self) -> None:
        self._refresh_lines([self.episode])

    # --- pictures: decoder thread -> _waiting -> terminal, one at a time

    def _request(self, sharp: bool) -> None:
        if self._decoder is None or not self.video.boxes:
            return
        self._sharp, self._moved = sharp, time.monotonic()
        self._waiting = [p for p in self._waiting if not p.is_sharp]
        quality = SHARP if sharp else self._pacer.quality
        self._decoder.request(
            FrameRequest(
                self.episode,
                self.frame,
                self.video.sizes(quality.scale),
                self.video.cells(),
                quality.colours,
                None if sharp else self._pacer.level,
            )
        )

    def _deliver(self, dataset: Dataset, frames: FrameSet) -> None:
        """Called in the decoder's thread."""
        self.post_message(self.Decoded(dataset, self.video.paint(frames)))

    def on_lazy_le_robot_decoded(self, message: Decoded) -> None:
        if message.dataset is self.dataset:  # not one that was replaced by saving
            painting = message.painting
            if painting.is_sharp and not self._sharp:
                return  # something has moved since
            if painting.is_sharp:
                self._sharp_size = painting.size
            self._waiting = painting.parts() if painting.is_sharp else [painting]
            self._show_waiting()

    def _show_waiting(self) -> None:
        now = time.monotonic()
        if not self._waiting or self._driver is None:
            return
        if not self._pacer.ready(now):
            wait = self._pacer.wait(now)
            if wait is not None and wait < 1 / 30:  # sooner than the next tick
                if self._send_timer is not None:
                    self._send_timer.stop()
                self._send_timer = self.set_timer(wait + 0.001, self._show_waiting)
            return
        if (
            self._pacer.asks == "always"
            and self._pacer.round_trip is None
            and now - self._started < self._pacer.timeout
        ):
            return  # still being measured
        painting = self._waiting.pop(0)
        self._pacer.sent(now, painting.size, painting.frames.request.level)
        codes = self.video.show(painting)
        if self._pacer.asks == "once":
            self._ask_terminal()  # the time between the two answers is that of the picture
        if codes:
            self._driver.write(codes)
        self.shown_frames += 1
        self.call_after_refresh(self._ask_terminal)

    def _ask_terminal(self) -> None:
        if self._driver is None or not self._pacer.wants_answer:
            return
        through = self.terminal.asks == "once"  # the way that the pictures take
        self._driver.write(through_tmux(ASK_TERMINAL) if through else ASK_TERMINAL)

    def _measure(self) -> None:
        if self._pacer.asks != "always":
            return
        self._pinged = time.monotonic()
        self._ask_terminal()

    def on_cursor_position(self) -> None:
        now = time.monotonic()
        if self._pinged is None and self._pacer.asks == "always":
            return
        if self._pinged is not None and self._pacer.round_trip is None and not self.shown_frames:
            self._pacer.round_trip = now - self._pinged
        else:
            self._pacer.answered(now)
        self._show_waiting()

    def on_resize(self) -> None:
        self.call_after_refresh(self._resized)

    def _resized(self) -> None:
        room = self.main.size.height
        self.video.fit(room - OTHER_ROWS - max(6, room // 4))

    def on_video_panel_laid_out(self) -> None:
        self._request(sharp=True)

    # --- moving through the episode

    def _tick(self) -> None:
        if not self.is_running:
            return
        self._show_waiting()
        now = time.monotonic()
        if self.playing:
            began, first = self._play_from
            last = self._play_end(first)
            frame = min(last, first + int((now - began) * self.dataset.fps))
            if frame != self.frame:
                self.frame = frame
                self._refresh_position()
                if not self._waiting:  # otherwise the terminal is behind already
                    self._request(sharp=False)
            if frame == last:
                self._pause()
        elif not self._sharp and now - self._moved > self._settle:
            self._request(sharp=True)

    @property
    def _settle(self) -> float:
        return min(LONGEST_SETTLE, max(SETTLE, self._pacer.seconds(self._sharp_size) / 2))

    def _play_end(self, first: int) -> int:
        start, end = self.session.kept(self.episode)
        return end - 1 if start <= first < end else self.length - 1

    def _pause(self) -> None:
        if self.playing:
            self.playing = False
            self._refresh_position()

    def _go(self, frame: int) -> None:
        frame = max(0, min(self.length - 1, frame))
        if frame != self.frame:
            self.frame = frame
            self._refresh_position()
            self._request(sharp=False)

    def action_play(self) -> None:
        if self.playing:
            self._pause()
            return
        if self.frame >= self._play_end(self.frame):
            self._go(self.session.kept(self.episode)[0])
        self._play()

    def _play(self) -> None:
        self.playing, self._play_from = True, (time.monotonic(), self.frame)
        self._refresh_position()

    def action_step(self, frames: int) -> None:
        self._pause()
        self._go(self.frame + frames)

    def action_jump(self, end: int) -> None:
        self._pause()
        start, stop = self.session.kept(self.episode)
        self._go(stop - 1 if end else start)

    def action_episode(self, step: int) -> None:
        """Go up or down in the list."""
        place = self._places.get(self.episode)
        if place is None:  # hidden: it was opened to show what has been undone
            beside = [e for e in self.shown if (e > self.episode) == (step > 0)]
            if beside:
                self.show_episode(min(beside) if step > 0 else max(beside))
        elif 0 <= place + step < len(self.shown):
            self.show_episode(self.shown[place + step])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "episodes":
            index = self.shown[event.option_index]
            if index != self.episode:
                self.show_episode(index)

    def on_timeline_widget_stepped(self, message: TimelineWidget.Stepped) -> None:
        self.action_step(message.frames)

    def on_timeline_widget_moved(self, message: TimelineWidget.Moved) -> None:
        if self.playing:
            self._pause()
            self._resume = message.handle == "playhead"
        if message.handle != "playhead":
            if self._before_drag is None:
                self._before_drag = self.edit
            if message.handle == "start":
                edit = self.session.moved(self.episode, start=message.frame)
            else:
                edit = self.session.moved(self.episode, end=message.frame + 1)
            self.session.preview(self.episode, edit)
            start, end = self.session.kept(self.episode)
            self._go(start if message.handle == "start" else end - 1)
            self._refresh_edits()
        else:
            self._go(message.frame)
        if message.done:
            if self._before_drag is not None:
                settled = None if message.handle == "playhead" else message.handle
                before = self._before_drag
                self.session.apply(self.episode, self.edit, before=before, settled=settled)
                self._before_drag = None
                self._refresh_edits()
            if self._resume:
                self._resume = False
                self._play()

    # --- edits

    def _stage(self, edit: EpisodeEdit, settled: Side | None = None) -> None:
        self.session.apply(self.episode, edit, settled=settled)
        self._refresh_edits()

    def action_cut(self, side: str) -> None:
        if side == "start":
            self._stage(self.session.moved(self.episode, start=self.frame), "start")
        else:
            self._stage(self.session.moved(self.episode, end=self.frame + 1), "end")

    def action_keep_all(self) -> None:
        self._stage(replace(self.edit, start=0, end=None))

    def action_delete(self) -> None:
        self._stage(replace(self.edit, deleted=not self.edit.deleted))

    def action_delete_shown(self) -> None:
        if not self.condition:
            self.notify("D is for the episodes that a filter shows: press / first")
            return
        delete = not all(self.session.get(index).deleted for index in self.shown)
        if delete and not set(self._kept()) - self._places.keys():
            self.notify("At least one episode has to stay", severity="warning")
            return
        count = self.session.apply_many(
            {index: replace(self.session.get(index), deleted=delete) for index in self.shown}
        )
        self._refresh_lines(self.shown)
        what = "marked for deletion" if delete else "no longer marked for deletion"
        self.notify(f"{count} episodes {what}; u takes it back")

    # --- flags: a first look at all episodes, before cutting any

    def action_flag(self, side: Side) -> None:
        if self.edit.deleted:
            self.notify("It is marked for deletion")
            return
        is_set = self.session.flag(self.episode, side)
        self._refresh_edits()
        if is_set:
            self.action_episode(1)

    def action_next_flag(self, step: int) -> None:
        places = sorted(
            (self._places[episode], SIDES.index(side))
            for episode, side in self.session.flagged()
            if episode in self._places
        )
        if not places:
            who = "None of the episodes shown" if self.condition else "No episode"
            self.notify(f"{who} has a flag: b and e set them")
            return
        at_end = self.frame == self.session.kept(self.episode)[1] - 1
        here = (self._places.get(self.episode, -1), int(at_end))
        if step > 0:
            place, side = next((p for p in places if p > here), places[0])
        else:
            place, side = max((p for p in places if p < here), default=places[-1])
        episode = self.shown[place]
        self.show_episode(episode)
        if SIDES[side] == "end":
            self._go(self.session.kept(episode)[1] - 1)

    @work
    async def action_cut_many(self, side: Side) -> None:
        self._pause()
        kept, task = self._kept(), self._task_of(self.episode)
        choices = self._shown_among(kept) | {
            f"episodes with a bad {side}": [e for e, s in self.session.flagged() if s == side],
            "episodes with the task of this one": [e for e in kept if self._task_of(e) == task],
            "all episodes": kept,
        }
        frames = self.frame if side == "start" else self.length - 1 - self.frame
        dialog = CutDialog(side, choices, max(1, frames), self.dataset.fps)
        cuts = await self.push_screen_wait(dialog)
        if cuts is None:
            return
        count, too_short = self.session.cut_many(cuts.episodes, side, cuts.frames)
        self._refresh_lines(cuts.episodes)
        text = f"{count} episodes changed; u takes it back"
        if too_short:
            text += f"\n{too_short} are too short for that and were left alone"
        self.notify(text)

    def _shown_among(self, episodes: Iterable[int]) -> dict[str, list[int]]:
        """What to choose first when many episodes are changed; nothing without a filter."""
        if not self.condition:
            return {}
        return {"episodes that the filter shows": [e for e in episodes if e in self._places]}

    def _task_of(self, index: int) -> str:
        return self.session.get(index).task or self.dataset.episodes[index].task

    def _flags_left(self) -> str:
        """A line for the questions before something final; empty when there are no flags."""
        flagged = {episode for episode, _ in self.session.flagged()}
        if not flagged:
            return ""
        what = "1 episode is" if len(flagged) == 1 else f"{len(flagged)} episodes are"
        how = "n shows them" if flagged <= self._places.keys() else "the filter hides some"
        return f"\n{what} still flagged for a bad start or end ({how})."

    def _notes(self) -> str:
        """What to know before something that is done to all episodes, a line for each."""
        if not self.condition:
            return self._flags_left()
        total = len(self.dataset.episodes)
        return f"{self._flags_left()}\nThe filter only hides: this is about all {total} episodes."

    def action_undo(self) -> None:
        episodes = self.session.undo()
        if not episodes:
            self.notify("Nothing to undo")
            return
        self._refresh_lines(episodes)
        if self.episode not in episodes:
            self.show_episode(next((e for e in episodes if e in self._places), episodes[0]))

    @work
    async def action_task(self) -> None:
        episode, recorded = self.episode, self.dataset.episodes[self.episode].task
        used = [e.task for e in self.session.edits.values() if e.task]
        choices = list(dict.fromkeys([recorded, *self.dataset.tasks, *used]))
        task = await self.push_screen_wait(
            TextDialog(f"Task of episode {episode}", self.edit.task or recorded, choices)
        )
        if task is not None and episode == self.episode:
            self._stage(replace(self.edit, task=None if task == recorded else task))

    @work
    async def action_channels(self) -> None:
        chosen = await self.push_screen_wait(ChannelDialog(self.dataset.channels, self.chosen))
        if chosen is not None:
            self.chosen = chosen
            self._load_curves()

    # --- saving and leaving

    def _summary(self) -> str:
        edits = self.session.edits
        lengths = self.session.lengths
        counts = {
            "deleted": sum(e.deleted for e in edits.values()),
            "trimmed": sum(e.is_trimmed(lengths[i]) and not e.deleted for i, e in edits.items()),
            "with a new task": sum(e.task is not None and not e.deleted for e in edits.values()),
        }
        return ", ".join(f"{n} {what}" for what, n in counts.items() if n)

    async def _look_around(self) -> Surroundings | None:
        """What is known of the computer that has the dataset. If that has to be asked for, and
        there is no answer, the user is told why."""
        if not self.host:
            return Surroundings(self.dataset.root)
        if self._around is None:
            dataset = self.dataset
            try:
                around = await in_background(partial(look_around, dataset.root))
            except (saving.SaveError, OSError) as error:
                self.push_screen(MessageDialog(str(error)))
                return None
            if dataset is not self.dataset:
                return None
            self._around = around
        return self._around

    async def _where_to_save(self) -> Surroundings | None:
        """The same, if LeRobot is there."""
        around = await self._look_around()
        if around is None or around.can_save:
            return around
        hint = backend.INSTALL_HINT
        if around.host:
            hint = f"Saving needs LeRobot on {around.host}. There, run\n\n{INSTALL}"
        self.push_screen(MessageDialog(hint))
        return None

    def _has_marks(self) -> bool:
        self._pause()
        if not self.session.dirty:
            self.notify("Nothing to save")
        return self.session.dirty

    @work
    async def action_save(self) -> None:
        if not self._has_marks() or (around := await self._where_to_save()) is None:
            return
        root = address_of(self.dataset.root)
        if not around.is_replaceable:
            self.push_screen(MessageDialog(f"{root}\ncannot be replaced. Use w (save as)."))
            return
        text = f"Replace {root}?\n\n{self._summary()}{self._notes()}\n\n"
        if any(edit.deleted for edit in self.session.edits.values()):
            text += "Later episodes get new numbers: check what refers to them.\n"
        text += f"The original is moved to {around.backups}"
        if await self.push_screen_wait(ConfirmDialog(text, "Save")):
            self._save(None)

    @work
    async def action_save_as(self) -> None:
        if not self._has_marks() or (around := await self._where_to_save()) is None:
            return
        root = self.dataset.root
        where = f" on {around.host}" if around.host else ""
        answer = await self.push_screen_wait(
            TextDialog(
                f"Save as{where} ({self._summary()}){self._notes()}{download_note(around)}",
                around.new_name("_edited"),
            )
        )
        if answer is not None:
            self._save(root.with_segments(answer) if around.host else Path(answer).expanduser())

    def _save(self, target: Path | None, operation: Operation | None = None) -> None:
        edits = dict(self.session.edits)
        task = saving.SaveTask(self.dataset.root, edits, target, LOG, operation)
        title = f"Writing {address_of(target or self.dataset.root)}"
        self._start_task(task, ProgressDialog(title, task.cancel), partial(self._saved, operation))

    def _start_task(
        self,
        task: saving.SaveTask | UploadTask,
        dialog: ProgressDialog,
        finished: Callable[[str | saving.SaveResult], object],
    ) -> None:
        """Run a task, show its steps, and hand what it yields last to ``finished``."""
        self._pause()
        self._task_running = task
        self.push_screen(dialog)
        self._follow(task, dialog, finished)

    @work(thread=True)
    def _follow(
        self,
        task: saving.SaveTask | UploadTask,
        dialog: ProgressDialog,
        finished: Callable[[str | saving.SaveResult], object],
    ) -> None:
        last: str | saving.SaveResult = ""
        try:
            for last in task.run():
                if isinstance(last, str):
                    self.call_from_thread(dialog.add, last)
        except saving.Cancelled:
            self.call_from_thread(self._stopped, dialog, None)
        except saving.Unsure as error:
            self.call_from_thread(self._stopped, dialog, str(error), True)
        except (saving.SaveError, OSError, ValueError) as error:
            self.call_from_thread(self._stopped, dialog, str(error))
        else:
            self.call_from_thread(dialog.dismiss, None)
            self.call_from_thread(finished, last)
        finally:
            self._task_running = None

    def _stopped(self, dialog: ProgressDialog, error: str | None, unsure: bool = False) -> None:
        dialog.dismiss(None)
        if unsure:
            self.push_screen(MessageDialog(f"It is not known whether it is saved.\n\n{error}"))
            return
        if error is None and isinstance(self._task_running, UploadTask):
            self.notify("Cancelled. Part of it may be on the Hub already.")
        elif error is None:
            self.notify("Cancelled. Nothing was changed.")
        elif isinstance(self._task_running, UploadTask):
            self.push_screen(MessageDialog(f"Not uploaded.\n\n{error}"))
        else:
            self.push_screen(MessageDialog(f"Not saved. The dataset is as it was.\n\n{error}"))

    async def _reopen(self, path: Path) -> Dataset:
        """What has been saved. If it is not on this computer, it takes a while."""
        if not self.host:
            return Dataset.open(path)
        dialog = ProgressDialog(f"Opening {address_of(path)}", lambda: False)
        self.push_screen(dialog)
        try:
            return await in_background(partial(open_dataset, path))
        finally:
            dialog.dismiss(None)

    @work
    async def _saved(self, operation: Operation | None, result: str | saving.SaveResult) -> None:
        assert isinstance(result, saving.SaveResult)
        self._around = None  # there is another dataset nearby now, or this one is another
        text = f"Saved {address_of(result.path)}\n"
        if isinstance(operation, Split):
            for part in result.parts:
                text += f"  {part.path.name}: {part.episodes} episodes, {part.frames} frames\n"
            text += "Checked. This dataset is unchanged."
        else:
            text += f"{result.episodes} episodes, {result.frames} frames, checked."
            numbers = {k.source: k.index for k in saving.plan(self.dataset, self.session.edits)}
            # A filter goes on showing the same episodes. It is not applied again: it could be
            # about their numbers, which may be those of others now.
            shown = [numbers[index] for index in self.shown if index in numbers]
            flags: dict[int, Flags] = {}
            if operation is None or result.backup is not None:
                # The marks are part of the dataset now. The flags are still to be looked at.
                flags = {new: self.session.flags_of(old) for old, new in numbers.items()}
                self.session.clear()
            try:
                dataset = await self._reopen(result.path)
            except (DatasetError, OSError) as error:
                self.push_screen(MessageDialog(f"{text}\n\nIt cannot be opened: {error}"))
                return
            self.show_dataset(dataset, flags, [] if isinstance(operation, Merge) else shown)
        if result.unused_frames:
            text += (
                f"\n\nWARNING: {result.unused_frames} trimmed frames are still in the videos.\n"
                f"They are not built as expected; see {self._log_name}"
            )
        if result.backup is not None:
            text += f"\n\nThe original is in\n{result.backup}"
        if result.not_carried_over:
            text += "\n\nNot part of the new dataset:\n" + "\n".join(result.not_carried_over)
        self.push_screen(MessageDialog(text))

    @property
    def _log_name(self) -> str:
        there = connection_of(self.dataset.root)
        return str(LOG) if there is None else f"{LOG.name} on {there.host}"

    def show_dataset(
        self,
        dataset: Dataset,
        flags: Mapping[int, Flags] | None = None,
        shown: list[int] | None = None,
    ) -> None:
        self.dataset = dataset
        self.session = self._session()
        if flags:
            self.session.restore_flags(flags)
        self.chosen = [c for c in self.chosen if c in self.dataset.channels]
        self._load_dataset(shown)

    # --- tools for the whole dataset

    def _kept(self) -> list[int]:
        episodes = range(len(self.dataset.episodes))
        return [index for index in episodes if not self.session.get(index).deleted]

    @work
    async def action_tools(self) -> None:
        self._pause()
        choice = await self.push_screen_wait(ToolMenu(tools_for(self.dataset)))
        if choice == "info":
            if (around := await self._look_around()) is not None:
                self.push_screen(MessageDialog(describe(self.dataset, around)))
        elif choice == "upload":
            self.action_upload()
        elif choice is not None:
            if (around := await self._where_to_save()) is None:
                return
            if choice == "unused" and (await self._unused_frames(around)) is None:
                return
            dialog = DIALOGS[choice](self.dataset, self._kept(), self.session.dirty, around)
            shown = sorted(self._places.keys() & set(self._kept()))
            if isinstance(dialog, SplitDialog) and self.condition and shown:
                dialog.parts = f"selected {' '.join(episode_ranges(shown))}"
            order = await self.push_screen_wait(dialog)
            if order is not None:
                self._save(order.target, order.operation)

    @work
    async def action_tasks(self) -> None:
        current, every = self._task_of(self.episode), range(len(self.dataset.episodes))
        choices = self._shown_among(every) | {
            "episodes with this task": [e for e in every if self._task_of(e) == current],
            "all episodes": list(every),
        }
        change = await self.push_screen_wait(TasksDialog(current, choices))
        if change is None:
            return
        edits = {}
        for index in change.episodes:
            recorded = self.dataset.episodes[index].task
            task = None if change.task == recorded else change.task
            edits[index] = replace(self.session.get(index), task=task)
        count = self.session.apply_many(edits)
        self._refresh_lines(edits)
        self.notify(f"{count} episodes changed; u takes it back")

    def _refresh_lines(self, episodes: Iterable[int]) -> None:
        for index in episodes:
            if (place := self._places.get(index)) is not None:
                self.episodes.replace_option_prompt_at_index(place, self._episode_line(index))
        self._refresh_position()

    @work
    async def action_upload(self) -> None:
        if (around := await self._where_to_save()) is None:
            return
        if self.session.dirty:
            self.push_screen(
                MessageDialog("There are unsaved marks. Save them first, or undo them.")
            )
            return
        self.notify("Asking the Hugging Face Hub who you are ...")
        try:
            account = await asyncio.to_thread(around.hub_account)
        except Exception as error:  # no connection, or the login is no longer good
            self.push_screen(MessageDialog(f"The Hugging Face Hub does not let you in.\n\n{error}"))
            return
        if account is None:
            where = f" on {self.host}" if self.host else ""
            self.push_screen(
                MessageDialog(f"Log in to the Hugging Face Hub{where} first:\n\nhf auth login")
            )
            return
        upload = await self.push_screen_wait(UploadDialog(account, self.dataset.name))
        if upload is None:
            return
        try:
            found = await asyncio.to_thread(around.hub_visibility, upload.repo_id)
        except Exception as error:
            self.push_screen(MessageDialog(f"Not uploaded.\n\n{error}"))
            return
        if (unused := await self._unused_frames(around)) is None:
            return  # not only a warning is at stake: a file is broken
        text = self._upload_text(upload, found, unused, around.size)
        if await self.push_screen_wait(ConfirmDialog(text, "Upload")):
            task = UploadTask(self.dataset.root, upload, LOG)
            dialog = ProgressDialog(f"Uploading to {upload.address}", task.cancel)
            self._start_task(task, dialog, partial(self._uploaded, upload))

    def _uploaded(self, upload: Upload, _: str | saving.SaveResult) -> None:
        self.push_screen(MessageDialog(f"Uploaded to\n{upload.address}"))

    async def _unused_frames(self, around: Surroundings) -> int | None:
        """How many frames belong to no episode. None if the user had to be told why not."""
        try:
            return await asyncio.to_thread(lambda: around.unused_frames)
        except (saving.SaveError, OSError, ValueError) as error:
            self.push_screen(MessageDialog(f"The videos cannot be read.\n\n{error}"))
            return None

    def _upload_text(self, upload: Upload, found: str | None, unused: int, size: int) -> str:
        visible = "private" if upload.private else "PUBLIC: everyone can see and download it"
        text = f"Upload {self.dataset.name} ({megabytes(size)}) to\n{upload.address}?\n\n"
        if found is not None:
            text += f"It exists already and is {found}. That stays so.\n"
            text += "Files of the same name are replaced, its page too; others stay."
        else:
            text += f"It will be {visible}.\nLicense: {upload.license or 'none'}"
        if unused:
            text += (
                f"\n\nWARNING: the videos have {unused} frames that belong to no episode, such as\n"
                "trimmed ones. They would be uploaded too. To take them out first, cancel and\n"
                "choose 'Remove trimmed frames from the videos' in the tools (m)."
            )
        if notes := self._notes():
            text += f"\n{notes}"
        return text

    def action_help(self) -> None:
        self.push_screen(MessageDialog(HELP))

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        return self.can_go_back if action == "go_back" else super().check_action(action, parameters)

    @work
    async def action_leave(self) -> None:
        if await self._may_leave("Quit"):
            self.exit()

    @work
    async def action_go_back(self) -> None:
        if await self._may_leave("Go back"):
            self.went_back = True
            self.exit()

    async def _may_leave(self, how: str) -> bool:
        self._pause()
        return not self.session.dirty or await self.push_screen_wait(
            ConfirmDialog(
                f"{how} without saving?\n\n{self._summary()}\n\n"
                "These marks are remembered for the next time.",
                how,
            )
        )
