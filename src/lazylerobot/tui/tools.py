"""The menu of operations on the whole dataset, and a dialog for each."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import av
from textual.app import ComposeResult
from textual.binding import BindingType
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    Input,
    OptionList,
    RadioButton,
    RadioSet,
    Select,
    SelectionList,
    Static,
)
from textual.widgets.option_list import Option
from textual.widgets.selection_list import Selection

from lazylerobot.dataset.reader import INFO, Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit.operations import OperationError
from lazylerobot.edit.save import is_replaceable, size_on_disk
from lazylerobot.edit.session import Side
from lazylerobot.edit.trim import unused_frames
from lazylerobot.edit.upload import Upload
from lazylerobot.tui.dialogs import STYLE

CODECS = {
    "libsvtav1": "AV1 (libsvtav1), LeRobot's default",
    "h264": "H.264, fast to decode",
    "hevc": "HEVC (H.265)",
    "libaom-av1": "AV1 (libaom), slow",
    "h264_videotoolbox": "H.264 on Apple hardware",
    "hevc_videotoolbox": "HEVC on Apple hardware",
}


def available_codecs() -> dict[str, str]:
    found = {}
    for name, label in CODECS.items():
        try:
            av.codec.Codec(name, "w")
        except ValueError:
            continue
        found[name] = label
    return found


def duration(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"


def megabytes(size: float) -> str:
    return f"{size / 1e9:.2f} GB" if size >= 1e9 else f"{size / 1e6:.1f} MB"


# --- the menu


@dataclass(frozen=True)
class Tool:
    key: str
    label: str
    why_not: str | None = None
    """Why it cannot be used with this dataset."""


def tools_for(dataset: Dataset) -> list[Tool]:
    kinds = {f.dtype for f in dataset.features.values() if f.is_visual}
    no_video = _unless("video" in kinds, "no video")
    several = _unless(len(dataset.episodes) > 1, "1 episode")
    return [
        Tool("merge", "Merge with other datasets"),
        Tool("split", "Split into several datasets", several),
        Tool("remove", "Remove features"),
        Tool("reencode", "Encode the videos again", no_video),
        Tool("convert", "Turn images into video", _unless(kinds == {"image"}, "no images")),
        Tool("stats", "Compute the statistics again"),
        Tool("unused", "Remove trimmed frames from the videos", no_video),
        Tool("info", "About this dataset"),
        Tool("upload", "Upload to the Hugging Face Hub"),
    ]


def _unless(condition: bool, reason: str) -> str | None:
    return None if condition else reason


class ToolMenu(ModalScreen[str | None]):
    DEFAULT_CSS = STYLE.format(name="ToolMenu") + "ToolMenu > Vertical { width: 50; }"
    BINDINGS: ClassVar[list[BindingType]] = [("escape,m,q", "close", "Close")]

    def __init__(self, tools: Sequence[Tool]) -> None:
        super().__init__()
        self._tools = tools

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("Tools for the whole dataset")
            yield OptionList(
                *(
                    Option(
                        f"{tool.label} ({tool.why_not})" if tool.why_not else tool.label,
                        id=tool.key,
                        disabled=tool.why_not is not None,
                    )
                    for tool in self._tools
                ),
                markup=False,
            )

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option_id)

    def action_close(self) -> None:
        self.dismiss(None)


# --- what the dialogs have in common


@dataclass(frozen=True)
class Order:
    operation: ops.Operation
    target: Path | None
    """Where the new dataset goes; None replaces this one."""


class OperationDialog(ModalScreen[Order | None]):
    """Asks for the details, and says at once what will come of them."""

    TITLE_TEXT: ClassVar[str] = ""
    HINT: ClassVar[str] = ""
    SUFFIX: ClassVar[str] = "_new"
    CAN_REPLACE: ClassVar[bool] = False
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]
    DEFAULT_CSS = (
        STYLE.format(name="OperationDialog")
        + """
    OperationDialog .row { layout: horizontal; margin-top: 1; align-horizontal: left; }
    OperationDialog .row > Static { width: 26; padding-top: 1; }
    OperationDialog .row > Input, OperationDialog .row > Select { width: 1fr; margin-top: 0; }
    OperationDialog Checkbox { margin-top: 1; background: transparent; border: none; }
    OperationDialog #outcome { margin-top: 1; color: $text-muted; }
    OperationDialog #outcome.wrong { color: $text-error; }
    """
    )

    def __init__(self, dataset: Dataset, kept: Sequence[int], marked: bool) -> None:
        """``kept`` are the episodes that are not marked for deletion."""
        super().__init__()
        self.dataset, self.kept, self.marked = dataset, kept, marked

    def fields(self) -> Iterable[Widget]:
        return ()

    def operation(self) -> ops.Operation:
        """What the fields describe. Raises OperationError when they make no sense."""
        raise NotImplementedError

    def outcome(self, operation: ops.Operation) -> str:
        return ""

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"[b]{self.TITLE_TEXT}[/b]")
            if self.HINT:
                yield Static(self.HINT, markup=False)
            yield from self.fields()
            if self.CAN_REPLACE and is_replaceable(self.dataset.root):
                yield Checkbox("replace this dataset (the original goes to _backup/)", id="replace")
            root = self.dataset.root
            yield self.row("write to", Input(f"{root}{self.SUFFIX}", id="target"))
            yield Static(id="outcome", markup=False)
            with Horizontal():
                yield Button("Cancel", id="cancel")
                yield Button("Start", id="start", variant="primary")

    @staticmethod
    def row(label: str, field: Widget) -> Horizontal:
        return Horizontal(Static(label), field, classes="row")

    def on_mount(self) -> None:
        self.refresh_outcome()

    def _order(self) -> Order:
        operation = self.operation()
        ops.check(operation, self.dataset)
        if self._replaces():
            return Order(operation, None)
        text = self.query_one("#target", Input).value.strip()
        if not text:
            raise OperationError("say where to write the new dataset")
        target = Path(text).expanduser()
        if target.exists():
            raise OperationError(f"{target} already exists")
        return Order(operation, target)

    def _replaces(self) -> bool:
        return any(box.value for box in self.query("#replace").results(Checkbox))

    def refresh_outcome(self) -> None:
        if not self.is_mounted:
            return
        self.query_one("#target", Input).disabled = self._replaces()
        shown = self.query_one("#outcome", Static)
        try:
            text, wrong = self.outcome(self._order().operation), False
            if self.marked:
                text += "\nYour unsaved marks are applied first."
        except (OperationError, OSError) as error:
            text, wrong = str(error), True
        shown.set_class(wrong, "wrong")
        shown.update(text.strip())
        self.query_one("#start", Button).disabled = wrong

    def on_input_changed(self) -> None:
        self.refresh_outcome()

    def on_checkbox_changed(self) -> None:
        self.refresh_outcome()

    def on_select_changed(self) -> None:
        self.refresh_outcome()

    def on_input_submitted(self) -> None:
        self._start()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "start":
            self._start()
        else:
            self.dismiss(None)

    def _start(self) -> None:
        try:
            order = self._order()
        except (OperationError, OSError):
            self.refresh_outcome()
            return
        self.dismiss(order)

    def action_cancel(self) -> None:
        self.dismiss(None)

    def number(self, name: str, smallest: int = 0, optional: bool = False) -> int | None:
        text = self.query_one(f"#{name}", Input).value.strip()
        if not text and optional:
            return None
        if not text.isdigit() or int(text) < smallest:
            raise OperationError(f"{name}: a whole number from {smallest}")
        return int(text)

    def seconds(self, episodes: Iterable[int]) -> str:
        frames = sum(self.dataset.episodes[index].length for index in episodes)
        return duration(frames / self.dataset.fps)


# --- the operations


class MergeDialog(OperationDialog):
    TITLE_TEXT = "Merge with other datasets"
    HINT = "They are added after this one, in the order you choose them."
    SUFFIX = "_merged"

    def __init__(self, dataset: Dataset, kept: Sequence[int], marked: bool) -> None:
        super().__init__(dataset, kept, marked)
        self._found = nearby(dataset)
        self._chosen: list[Path] = []

    def fields(self) -> Iterable[Widget]:
        yield SelectionList[Path](*(self._line(path) for path in self._found), id="datasets")
        yield Input(placeholder="path of another dataset, then enter", id="other")

    def _line(self, path: Path) -> Selection[Path]:
        info = self._found[path]
        reason = ops.why_not_mergeable(self.dataset, info)
        seconds = info["total_frames"] / info["fps"]
        text = f"{path.name}  {info['total_episodes']} episodes, {duration(seconds)}"
        if reason:
            text = f"{path.name}  does not fit: {reason}"
        return Selection(text, path, path in self._chosen, disabled=reason is not None)

    def on_selection_list_selection_toggled(
        self, event: SelectionList.SelectionToggled[Path]
    ) -> None:
        path = event.selection.value
        if path in self._chosen:
            self._chosen.remove(path)
        else:
            self._chosen.append(path)
        self.refresh_outcome()

    def on_input_submitted(self, event: Input.Submitted) -> None:  # type: ignore[override]
        if event.input.id != "other":
            self._start()
            return
        path = Path(event.value.strip()).expanduser().resolve()
        if path == self.dataset.root or path in self._found:
            self.notify("It is in the list already" if path in self._found else "That is this one")
            return
        info = read_info(path)
        if info is None:
            self.notify(f"{path} is not a dataset", severity="error")
            return
        self._found[path] = info
        if ops.why_not_mergeable(self.dataset, info) is None:
            self._chosen.append(path)
        self.query_one("#datasets", SelectionList).add_option(self._line(path))
        event.input.value = ""
        self.refresh_outcome()

    def operation(self) -> ops.Merge:
        return ops.Merge(tuple(self._chosen))

    def outcome(self, operation: ops.Operation) -> str:
        episodes = len(self.kept) + sum(self._found[p]["total_episodes"] for p in self._chosen)
        names = " + ".join([self.dataset.name, *(path.name for path in self._chosen)])
        return f"{names}\n{episodes} episodes"


def read_info(root: Path) -> dict[str, Any] | None:
    try:
        info: dict[str, Any] = json.loads((root / INFO).read_text())
    except (OSError, ValueError):
        return None
    return info if info.get("total_episodes") and "features" in info else None


def nearby(dataset: Dataset) -> dict[Path, dict[str, Any]]:
    """The datasets in the same directory."""
    found = {}
    for path in sorted(dataset.root.parent.iterdir()):
        if path != dataset.root and not path.name.startswith("."):
            info = read_info(path)
            if info is not None:
                found[path] = info
    return found


class SplitDialog(OperationDialog):
    TITLE_TEXT = "Split into several datasets"
    HINT = (
        "Give each part a name and a share, or episode numbers:\n"
        "  train 0.8, val 0.2        train 0-39, val 40-44 47"
    )
    SUFFIX = "_split"

    def fields(self) -> Iterable[Widget]:
        yield Input("train 0.8, val 0.2", id="parts")

    def operation(self) -> ops.Split:
        return ops.parse_split(self.query_one("#parts", Input).value, self.kept)

    def outcome(self, operation: ops.Operation) -> str:
        assert isinstance(operation, ops.Split)
        lines = [
            f"{name}: {len(part)} episodes, {self.seconds(part)}  ({_ranges(part)})"
            for name, part in operation.parts.items()
        ]
        left = sorted(set(self.kept) - {e for part in operation.parts.values() for e in part})
        if left:
            lines.append(f"in no part: {_ranges(left)}")
        return "\n".join(lines)


def _ranges(numbers: Sequence[int]) -> str:
    """0-3, 5, 7-9"""
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][1] + 1:
            groups[-1][1] = number
        else:
            groups.append([number, number])
    shown = [f"{a}-{b}" if a != b else f"{a}" for a, b in groups]
    return ", ".join(shown if len(shown) <= 8 else [*shown[:7], "..."])


class RemoveFeaturesDialog(OperationDialog):
    TITLE_TEXT = "Remove features"
    HINT = "space: choose"
    SUFFIX = "_reduced"
    CAN_REPLACE = True

    def fields(self) -> Iterable[Widget]:
        yield SelectionList[str](
            *(
                (f"{key}  {feature.dtype} {'x'.join(map(str, feature.shape))}", key)
                for key, feature in self.dataset.features.items()
                if key not in ops.REQUIRED_FEATURES
            ),
            id="features",
        )

    def on_selection_list_selected_changed(self) -> None:
        self.refresh_outcome()

    def operation(self) -> ops.RemoveFeatures:
        return ops.RemoveFeatures(tuple(self.query_one("#features", SelectionList).selected))

    def outcome(self, operation: ops.Operation) -> str:
        assert isinstance(operation, ops.RemoveFeatures)
        sizes = [
            sum(f.stat().st_size for f in (self.dataset.root / "videos" / name).rglob("*.mp4"))
            for name in operation.names
        ]
        text = f"Removes {', '.join(operation.names)}"
        return text + (f"\nand {megabytes(sum(sizes))} of video" if sum(sizes) else "")


class EncodingDialog(OperationDialog):
    """The fields for encoding video."""

    def fields(self) -> Iterable[Widget]:
        codecs = available_codecs()
        default = ops.Encoder()
        yield self.row(
            "codec",
            Select(
                [(label, name) for name, label in codecs.items()],
                value=default.vcodec if default.vcodec in codecs else next(iter(codecs)),
                allow_blank=False,
                id="codec",
            ),
        )
        yield self.row("quality (crf, less is better)", Input(str(default.crf), id="crf"))
        yield self.row("frames between keyframes", Input(str(default.g), id="interval"))
        yield self.row("preset (codec's own)", Input(placeholder="default", id="preset"))
        yield self.row("files at the same time", Input("2", id="workers"))

    def encoder(self) -> ops.Encoder:
        return ops.Encoder(
            vcodec=str(self.query_one("#codec", Select).value),
            crf=self.number("crf", optional=True),
            g=self.number("interval", 1, optional=True),
            preset=self.query_one("#preset", Input).value.strip() or None,
        )

    def at_once(self) -> int:
        return self.number("workers", 1) or 1

    def outcome(self, operation: ops.Operation) -> str:
        text = "This can take a while. Pictures lose a little quality each time."
        assert isinstance(operation, ops.Reencode | ops.ImagesToVideo)
        if (operation.encoder.g or 99) > 20:
            text += "\nFew keyframes make random access slow, in training too."
        return text


class ReencodeDialog(EncodingDialog):
    TITLE_TEXT = "Encode the videos again"
    HINT = "Depth maps are left as they are."
    SUFFIX = "_reencoded"
    CAN_REPLACE = True

    def operation(self) -> ops.Reencode:
        return ops.Reencode(self.encoder(), self.at_once())


class ConvertDialog(EncodingDialog):
    TITLE_TEXT = "Turn images into video"
    SUFFIX = "_video"

    def operation(self) -> ops.ImagesToVideo:
        return ops.ImagesToVideo(self.encoder(), self.at_once())


class StatsDialog(OperationDialog):
    TITLE_TEXT = "Compute the statistics again"
    HINT = (
        "For all numbers, such as state and action. The statistics of pictures are kept:\n"
        "LeRobot cannot compute them again yet."
    )
    SUFFIX = "_stats"
    CAN_REPLACE = True

    def fields(self) -> Iterable[Widget]:
        yield Checkbox("for actions relative to the state (use_relative_actions)", id="relative")
        yield self.row("chunk size of the policy", Input("50", id="chunk", disabled=True))
        yield self.row("joints that stay absolute", Input("gripper", id="exclude", disabled=True))

    def refresh_outcome(self) -> None:
        relative = self.query_one("#relative", Checkbox).value
        for name in ("chunk", "exclude"):
            self.query_one(f"#{name}", Input).disabled = not relative
        super().refresh_outcome()

    def operation(self) -> ops.RecomputeStats:
        names = re.split(r"[\s,]+", self.query_one("#exclude", Input).value.strip())
        return ops.RecomputeStats(
            relative_action=self.query_one("#relative", Checkbox).value,
            chunk_size=self.number("chunk", 1) or 1,
            exclude_joints=tuple(name for name in names if name),
        )

    def outcome(self, operation: ops.Operation) -> str:
        assert isinstance(operation, ops.RecomputeStats)
        return "Writes meta/stats.json" + (
            "\nPolicies that use absolute actions would be normalised wrongly with it."
            if operation.relative_action
            else ""
        )


class UnusedFramesDialog(OperationDialog):
    TITLE_TEXT = "Remove trimmed frames from the videos"
    HINT = (
        "lazylerobot up to 0.2.1 left the frames that it trimmed in the video files, where\n"
        "everyone who gets the dataset can see them. Saving takes them out now. This does it\n"
        "for a dataset that was trimmed before."
    )
    SUFFIX = "_cleaned"
    CAN_REPLACE = True

    def __init__(self, dataset: Dataset, kept: Sequence[int], marked: bool) -> None:
        super().__init__(dataset, kept, marked)
        self._unused = unused_frames(dataset)

    def operation(self) -> ops.RemoveUnusedFrames:
        if not self._unused:
            raise OperationError("there are none in this dataset")
        return ops.RemoveUnusedFrames()

    def outcome(self, operation: ops.Operation) -> str:
        return f"Removes {self._unused} frames that belong to no episode."


DIALOGS: Mapping[str, type[OperationDialog]] = {
    "merge": MergeDialog,
    "split": SplitDialog,
    "remove": RemoveFeaturesDialog,
    "reencode": ReencodeDialog,
    "convert": ConvertDialog,
    "stats": StatsDialog,
    "unused": UnusedFramesDialog,
}


# --- tasks of many episodes


@dataclass(frozen=True)
class TaskChange:
    everywhere: bool
    """For every episode, or only for those with the task of this one."""
    task: str


class TasksDialog(ModalScreen[TaskChange | None]):
    DEFAULT_CSS = STYLE.format(name="TasksDialog") + (
        "TasksDialog RadioSet { margin-top: 1; border: none; background: transparent; }"
    )
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    def __init__(self, task: str, same: int, total: int) -> None:
        super().__init__()
        self._text, self._same, self._total = task, same, total

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Change the task of many episodes[/b]")
            with RadioSet():
                yield RadioButton(f"the {self._same} episodes with this task", value=True)
                yield RadioButton(f"all {self._total} episodes")
            yield Input(self._text)

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.value.strip():
            everywhere = self.query_one(RadioSet).pressed_index == 1
            self.dismiss(TaskChange(everywhere, event.value.strip()))

    def action_cancel(self) -> None:
        self.dismiss(None)


# --- the start or the end of many episodes


@dataclass(frozen=True)
class ManyCuts:
    episodes: Sequence[int]
    frames: int


class CutDialog(ModalScreen[ManyCuts | None]):
    """Cut the same number of frames off many episodes."""

    DEFAULT_CSS = STYLE.format(name="CutDialog") + (
        "CutDialog RadioSet { margin-top: 1; border: none; background: transparent; }"
        "CutDialog #outcome { margin-top: 1; color: $text-muted; }"
        "CutDialog #outcome.wrong { color: $text-error; }"
    )
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    def __init__(
        self, side: Side, choices: Mapping[str, Sequence[int]], frames: int, fps: float
    ) -> None:
        """``choices`` are the episodes to choose between, by what they are called."""
        super().__init__()
        self._side, self._choices, self._frames, self._fps = side, choices, frames, fps

    def compose(self) -> ComposeResult:
        first = next((name for name, episodes in self._choices.items() if episodes), None)
        with Vertical():
            yield Static(f"[b]Cut the {self._side} of many episodes[/b]")
            with RadioSet():
                for name, episodes in self._choices.items():
                    yield RadioButton(
                        f"{name} ({len(episodes)})", value=name == first, disabled=not episodes
                    )
            yield Static(f"Frames to cut, counted from the {self._side} of the recording")
            yield Input(str(self._frames), id="frames")
            yield Static(id="outcome", markup=False)

    def on_mount(self) -> None:
        self.query_one(Input).focus()

    def _wanted(self) -> int | None:
        text = self.query_one(Input).value.strip()
        return int(text) if text.isdecimal() and int(text) > 0 else None

    def on_input_changed(self) -> None:
        frames, shown = self._wanted(), self.query_one("#outcome", Static)
        shown.set_class(frames is None, "wrong")
        shown.update(
            "a whole number from 1"
            if frames is None
            else f"{frames / self._fps:.2f}s of each. What is cut already stays cut."
        )

    def on_input_submitted(self) -> None:
        frames, chosen = self._wanted(), self.query_one(RadioSet).pressed_index
        if frames is not None and chosen >= 0:
            self.dismiss(ManyCuts(list(self._choices.values())[chosen], frames))

    def action_cancel(self) -> None:
        self.dismiss(None)


# --- uploading


class UploadDialog(ModalScreen[Upload | None]):
    DEFAULT_CSS = STYLE.format(name="UploadDialog") + (
        "UploadDialog Checkbox { margin-top: 1; background: transparent; border: none; }"
    )
    BINDINGS: ClassVar[list[BindingType]] = [("escape", "cancel", "Cancel")]

    def __init__(self, account: str, name: str) -> None:
        super().__init__()
        self._suggestion = f"{account}/{re.sub(r'[^A-Za-z0-9._-]+', '-', name)}"

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("[b]Upload to the Hugging Face Hub[/b]")
            yield Input(self._suggestion, id="repo")
            yield Checkbox("private: only you and those you invite can see it", True, id="private")
            yield Static("License, shown on its page (empty: none)")
            yield Input("apache-2.0", id="license")
            with Horizontal():
                yield Button("Cancel", id="cancel")
                yield Button("Continue", id="continue", variant="primary")

    def on_input_submitted(self) -> None:
        self._continue()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "continue":
            self._continue()
        else:
            self.dismiss(None)

    def _continue(self) -> None:
        repo = self.query_one("#repo", Input).value.strip()
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            self.notify("The name has the form account/dataset", severity="error")
            return
        private = self.query_one("#private", Checkbox).value
        self.dismiss(Upload(repo, private, self.query_one("#license", Input).value.strip() or None))

    def action_cancel(self) -> None:
        self.dismiss(None)


# --- about the dataset


def describe(dataset: Dataset) -> str:
    frames, info = dataset.total_frames, dataset.info
    count = len(dataset.episodes)
    rows = [
        ("path", str(dataset.root)),
        ("format", str(info.get("codebase_version"))),
        ("robot", str(info.get("robot_type"))),
        ("episodes", f"{count}, {duration(frames / dataset.fps / count)} each on average"),
        ("frames", f"{frames} at {dataset.fps:g} fps, {duration(frames / dataset.fps)}"),
        ("size", megabytes(size_on_disk(dataset.root))),
    ]
    lines = [f"{name:<10}{value}" for name, value in rows]
    lines += ["", "Tasks"]
    tasks = Counter(episode.task for episode in dataset.episodes)
    lines += [f"{number:>6}  {task}" for task, number in tasks.most_common()]
    lines += ["", "Features"]
    for key, feature in dataset.features.items():
        raw = info["features"][key].get("info") or {}
        codec = f", {raw['video.codec']}" if "video.codec" in raw else ""
        shape = "x".join(map(str, feature.shape))
        lines.append(f"  {key:<32} {feature.dtype} {shape}{codec}")
    return "\n".join(lines)
