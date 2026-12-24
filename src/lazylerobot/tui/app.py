"""The program's one screen: episodes, cameras, curves and the scrub bar."""

from __future__ import annotations

import time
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
from textual.widgets import Footer, OptionList, Static
from textual.widgets.option_list import Option

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Channel, Dataset, DatasetError, FloatArray
from lazylerobot.edit import save as saving
from lazylerobot.edit.session import EditSession, EpisodeEdit, state_dir
from lazylerobot.media.decoder import Decoder, FrameRequest, FrameSet
from lazylerobot.media.pacing import Pacer
from lazylerobot.media.terminal import Terminal
from lazylerobot.tui.dialogs import (
    ChannelDialog,
    ConfirmDialog,
    MessageDialog,
    ProgressDialog,
    TextDialog,
)
from lazylerobot.tui.timeline import Curve, CurvePanel, ScrubBar, TimelineWidget
from lazylerobot.tui.video import Painting, VideoPanel, camera_size

HELP = """\
space          play / pause       i  o     cut before / after here
, .   ← →      one frame          x        keep it all again
shift ← →      ten frames         d        mark for deletion
home end       ends of the cut    t        change the task
↑ ↓   k j      other episode      u        undo
c              choose curves      ctrl+s   save       w  save as

Drag with the mouse
  curves, upper line of the bar   move through the episode
  ┃ on the lower line             move the start or the end
  wheel                           one frame

Nothing is written to the dataset until you save. When you quit,
unsaved marks are remembered."""

ASK_TERMINAL = "\x1b[?2026$p"
"""A harmless question every terminal of interest answers, once it has shown what was
sent before it. Textual reports the answer as TerminalSupportsSynchronizedOutput."""

SETTLE = 0.15
"""Seconds without movement after which the picture is sent at full resolution."""


OTHER_ROWS = 3
"""Rows of the status line and the scrub bar."""


class LazyLeRobot(App[None]):
    TITLE = "lazylerobot"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #sidebar { width: 30; border-right: solid $panel; }
    #episodes { height: 1fr; border: none; padding: 0; background: $background; }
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
        Binding("i", "cut('start')", "Start"),
        Binding("o", "cut('end')", "End"),
        Binding("x", "keep_all", "Reset"),
        Binding("d", "delete", "Delete"),
        Binding("t", "task", "Task"),
        Binding("c", "channels", "Curves"),
        Binding("u", "undo", "Undo"),
        Binding("ctrl+s", "save", "Save"),
        Binding("w", "save_as", "Save as"),
        Binding("question_mark", "help", "Help"),
        Binding("q", "leave", "Quit"),
        Binding("ctrl+q,ctrl+c", "leave", "Quit", show=False, priority=True),
    ]

    @dataclass
    class Decoded(Message):
        dataset: Dataset
        painting: Painting

    def __init__(self, dataset: Dataset, terminal: Terminal) -> None:
        super().__init__()
        self.dataset, self.terminal = dataset, terminal
        self.video = VideoPanel(terminal, id="video")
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
        self._pacer = Pacer()
        self._waiting: Painting | None = None
        self._started = 0.0
        self._pinged: float | None = None
        self._moved = 0.0
        self._sharp = True
        """Whether the last request was for full resolution."""

    def _session(self) -> EditSession:
        lengths = [episode.length for episode in self.dataset.episodes]
        return EditSession.for_dataset(self.dataset.root, lengths, self.dataset.fingerprint())

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Static(id="dataset", markup=False)
                episodes = OptionList(id="episodes")
                episodes.can_focus = False
                yield episodes
            with Vertical(id="main"):
                yield self.video
                yield Static(id="status")
                yield CurvePanel(id="curves")
                yield ScrubBar(id="bar")
        yield Footer()

    def on_mount(self) -> None:
        self._started = time.monotonic()
        self._load_dataset()
        self.call_after_refresh(self._resized)
        self.set_interval(1 / min(30.0, self.dataset.fps), self._tick)

    def on_unmount(self) -> None:
        self.forget_pictures = self.video.forget()
        if self._decoder is not None:
            self._decoder.stop()

    # --- what is shown

    @property
    def edit(self) -> EpisodeEdit:
        return self.session.get(self.episode)

    @property
    def length(self) -> int:
        return self.dataset.episodes[self.episode].length

    def _load_dataset(self) -> None:
        if self._decoder is not None:
            self._decoder.stop()
        dataset, video = self.dataset, self.video
        self._decoder = Decoder(dataset, partial(self._deliver, dataset))
        video.set_cameras([(k, camera_size(dataset.features[k].shape)) for k in dataset.cameras])
        self.call_after_refresh(self._resized)
        base = self.screen_stack[0]
        base.query_one("#dataset", Static).update(
            f"{dataset.name}\n{len(dataset.episodes)} episodes · {dataset.total_frames} frames"
        )
        episodes = base.query_one(OptionList)
        episodes.clear_options()
        episodes.add_options([Option(self._episode_line(e.index)) for e in dataset.episodes])
        self.show_episode(min(self.episode, len(dataset.episodes) - 1))

    def _episode_line(self, index: int) -> Text:
        episode, edit = self.dataset.episodes[index], self.session.get(index)
        start, end = edit.kept(episode.length)
        mark = "✗" if edit.deleted else "✂" if edit.is_trimmed(episode.length) else " "
        if mark == " " and edit.task is not None:
            mark = "✎"
        line = Text(no_wrap=True, overflow="ellipsis")
        line.append(f"{index:>4} {mark} ", "bold")
        line.append(f"{(end - start) / self.dataset.fps:6.1f}s  ")
        line.append(edit.task or episode.task, "dim")
        if edit.deleted:
            line.stylize("strike red")
        elif not edit.is_empty:
            line.stylize("yellow")
        return line

    def show_episode(self, index: int) -> None:
        self._pause()
        self.episode, self.frame = index, 0
        self.frame = self.session.kept(index)[0]
        self.screen_stack[0].query_one(OptionList).highlighted = index
        self.video.clear()
        self._load_curves()
        self._refresh_position()
        self._request(sharp=True)

    def _load_curves(self) -> None:
        episode = self.dataset.episodes[self.episode]
        panel = self.screen_stack[0].query_one(CurvePanel)
        try:
            columns = self.dataset.read_columns(episode, [c.feature for c in self.chosen])
        except (DatasetError, OSError) as error:
            self.notify(str(error), severity="error")
            panel.set_curves([])
            return
        curves = []
        for channel in self.chosen:
            values = columns[channel.feature][:, channel.dim]
            curves.append(Curve(channel.label, values, *self._curve_range(channel, values)))
        panel.set_curves(curves)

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
        base = self.screen_stack[0]
        for widget in base.query(TimelineWidget):
            widget.show(self.length, self.frame, (start, end), self.edit.deleted)
        fps = self.dataset.fps
        status = Text(no_wrap=True, overflow="ellipsis")
        status.append("▶ " if self.playing else "⏸ ", "bold")
        status.append(f"episode {self.episode}  ", "bold")
        status.append(f"frame {self.frame} / {self.length - 1}  {self.frame / fps:.2f}s   ")
        if self.edit.deleted:
            status.append("marked for deletion   ", "bold red")
        elif self.edit.is_trimmed(self.length):
            seconds = (end - start) / fps
            status.append(
                f"keeps {start}-{end - 1} ({end - start} frames, {seconds:.2f}s)   ", "yellow"
            )
        status.append(self.edit.task or self.dataset.episodes[self.episode].task, "italic")
        base.query_one("#status", Static).update(status)

    def _refresh_edits(self) -> None:
        self.screen_stack[0].query_one(OptionList).replace_option_prompt_at_index(
            self.episode, self._episode_line(self.episode)
        )
        self._refresh_position()

    # --- pictures: decoder thread -> _waiting -> terminal, one at a time

    def _request(self, sharp: bool) -> None:
        if self._decoder is None or not self.video.boxes:
            return
        self._sharp, self._moved = sharp, time.monotonic()
        sizes = self.video.sizes(1.0 if sharp else self._pacer.scale)
        self._decoder.request(FrameRequest(self.episode, self.frame, sizes))

    def _deliver(self, dataset: Dataset, frames: FrameSet) -> None:
        """Called in the decoder's thread."""
        boxes = dict(self.video.boxes)
        if frames.request.sizes.keys() <= boxes.keys():
            self.post_message(self.Decoded(dataset, self.video.paint(frames, boxes)))

    def on_lazy_le_robot_decoded(self, message: Decoded) -> None:
        if message.dataset is self.dataset:  # not one that was replaced by saving
            self._waiting = message.painting
            self._show_waiting()

    def _show_waiting(self) -> None:
        now = time.monotonic()
        if self._waiting is None or self._driver is None or not self._pacer.ready(now):
            return
        if self._pacer.round_trip is None and now - self._started < self._pacer.timeout:
            return  # still being measured
        painting, self._waiting = self._waiting, None
        if painting.frames.request.episode != self.episode:
            return
        self._pacer.sent(now)
        codes = self.video.show(painting)
        if codes:
            self._driver.write(codes)
        self.shown_frames += 1
        self.call_after_refresh(self._ask_terminal)

    def _ask_terminal(self) -> None:
        if self._driver is not None:
            self._driver.write(ASK_TERMINAL)

    def on_terminal_supports_synchronized_output(self) -> None:
        now = time.monotonic()
        if self._pinged is None:  # the answer to Textual's own question at the start
            self._pinged = now
            self._ask_terminal()
            return
        if self._pacer.round_trip is None:
            self._pacer.round_trip = now - self._pinged
        else:
            self._pacer.answered(now)
        self._show_waiting()

    def on_resize(self) -> None:
        self.call_after_refresh(self._resized)

    def _resized(self) -> None:
        room = self.screen_stack[0].query_one("#main").size.height
        self.video.fit(room - OTHER_ROWS - max(6, room // 4))
        self.call_after_refresh(self._laid_out)

    def _laid_out(self) -> None:
        self.video.relayout()
        self._request(sharp=True)

    # --- moving through the episode

    def _tick(self) -> None:
        self._show_waiting()
        now = time.monotonic()
        if self.playing:
            began, first = self._play_from
            last = self._play_end(first)
            frame = min(last, first + int((now - began) * self.dataset.fps))
            if frame != self.frame:
                self.frame = frame
                self._refresh_position()
                if self._waiting is None:  # otherwise the terminal is behind already
                    self._request(sharp=False)
            if frame == last:
                self._pause()
        elif not self._sharp and now - self._moved > SETTLE:
            self._request(sharp=True)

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
        index = self.episode + step
        if 0 <= index < len(self.dataset.episodes):
            self.show_episode(index)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id == "episodes" and event.option_index != self.episode:
            self.show_episode(event.option_index)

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
                self.session.apply(self.episode, self.edit, before=self._before_drag)
                self._before_drag = None
            if self._resume:
                self._resume = False
                self._play()

    # --- edits

    def _stage(self, edit: EpisodeEdit) -> None:
        self.session.apply(self.episode, edit)
        self._refresh_edits()

    def action_cut(self, side: str) -> None:
        if side == "start":
            self._stage(self.session.moved(self.episode, start=self.frame))
        else:
            self._stage(self.session.moved(self.episode, end=self.frame + 1))

    def action_keep_all(self) -> None:
        self._stage(replace(self.edit, start=0, end=None))

    def action_delete(self) -> None:
        self._stage(replace(self.edit, deleted=not self.edit.deleted))

    def action_undo(self) -> None:
        episode = self.session.undo()
        if episode is None:
            self.notify("Nothing to undo")
        elif episode != self.episode:
            self.show_episode(episode)
        self._refresh_edits()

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

    def _can_save(self) -> bool:
        self._pause()
        if not self.session.dirty:
            self.notify("Nothing to save")
            return False
        if not backend.is_available():
            self.push_screen(MessageDialog(backend.INSTALL_HINT))
            return False
        return True

    @work
    async def action_save(self) -> None:
        if not self._can_save():
            return
        root = self.dataset.root
        if not saving.is_replaceable(root):
            self.push_screen(MessageDialog(f"{root}\ncannot be replaced. Use w (save as)."))
            return
        text = f"Replace {root}?\n\n{self._summary()}\n\n"
        if any(edit.deleted for edit in self.session.edits.values()):
            text += "Later episodes get new numbers: check what refers to them.\n"
        text += f"The original is moved to {saving.backup_path(root).parent}"
        if await self.push_screen_wait(ConfirmDialog(text, "Save")):
            self._save(None)

    @work
    async def action_save_as(self) -> None:
        if not self._can_save():
            return
        root = self.dataset.root
        answer = await self.push_screen_wait(
            TextDialog(f"Save as ({self._summary()})", f"{root.parent / root.name}_edited")
        )
        if answer is not None:
            self._save(Path(answer).expanduser())

    def _save(self, target: Path | None) -> None:
        dialog = ProgressDialog(target or self.dataset.root)
        self.push_screen(dialog)
        self._run_save(dict(self.session.edits), target, dialog)

    @work(thread=True)
    def _run_save(
        self, edits: dict[int, EpisodeEdit], target: Path | None, dialog: ProgressDialog
    ) -> None:
        try:
            for step in saving.run_in_subprocess(
                self.dataset.root, edits, target, state_dir() / "save.log"
            ):
                if isinstance(step, saving.SaveResult):
                    self.call_from_thread(self._saved, step, dialog)
                else:
                    self.call_from_thread(dialog.add, step)
        except (saving.SaveError, OSError, ValueError) as error:
            self.call_from_thread(self._save_failed, str(error), dialog)

    def _save_failed(self, error: str, dialog: ProgressDialog) -> None:
        dialog.dismiss(None)
        self.push_screen(MessageDialog(f"Not saved. The dataset is as it was.\n\n{error}"))

    def _saved(self, result: saving.SaveResult, dialog: ProgressDialog) -> None:
        dialog.dismiss(None)
        self.session.clear()
        self.dataset = Dataset.open(result.path)
        self.session = self._session()
        self.chosen = [c for c in self.chosen if c in self.dataset.channels]
        self._load_dataset()
        text = f"Saved {result.path}\n{result.episodes} episodes, {result.frames} frames, checked."
        if result.backup is not None:
            text += f"\n\nThe original is in\n{result.backup}"
        if result.not_carried_over:
            text += "\n\nNot part of the new dataset:\n" + "\n".join(result.not_carried_over)
        self.push_screen(MessageDialog(text))

    def action_help(self) -> None:
        self.push_screen(MessageDialog(HELP))

    @work
    async def action_leave(self) -> None:
        self._pause()
        if self.session.dirty and not await self.push_screen_wait(
            ConfirmDialog(
                f"Quit without saving?\n\n{self._summary()}\n\n"
                "These marks are remembered for the next time.",
                "Quit",
            )
        ):
            return
        self.exit()
