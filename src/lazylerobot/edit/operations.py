"""What can be done to a whole dataset, besides editing its episodes.

Each operation is a small description that can be checked, shown and sent to the process
that carries it out. The work itself is LeRobot's; see ``backends/lerobot.py``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from lazylerobot.dataset.reader import Dataset

REQUIRED_FEATURES = ("timestamp", "frame_index", "episode_index", "index", "task_index")
"""LeRobot cannot do without these."""


class OperationError(ValueError):
    """The operation makes no sense for this dataset; the message says why."""


@dataclass(frozen=True)
class Encoder:
    """How to encode video. The defaults are LeRobot's."""

    vcodec: str = "libsvtav1"
    crf: int | None = 30
    g: int | None = 2
    preset: str | None = None

    def options(self) -> dict[str, Any]:
        preset = self.preset
        number = int(preset) if preset is not None and preset.lstrip("-").isdigit() else preset
        return {"vcodec": self.vcodec, "crf": self.crf, "g": self.g, "preset": number}


@dataclass(frozen=True)
class Merge:
    kind: ClassVar[str] = "merge"
    others: tuple[Path, ...]
    """The datasets to add after this one, in order."""


@dataclass(frozen=True)
class Split:
    kind: ClassVar[str] = "split"
    parts: Mapping[str, tuple[int, ...]]
    """Episodes for each new dataset, numbered as they are before any edit."""


@dataclass(frozen=True)
class RemoveFeatures:
    kind: ClassVar[str] = "remove_features"
    names: tuple[str, ...]


@dataclass(frozen=True)
class Reencode:
    kind: ClassVar[str] = "reencode"
    encoder: Encoder = field(default_factory=Encoder)
    workers: int = 0


@dataclass(frozen=True)
class ImagesToVideo:
    kind: ClassVar[str] = "images_to_video"
    encoder: Encoder = field(default_factory=Encoder)
    workers: int = 4


@dataclass(frozen=True)
class RecomputeStats:
    kind: ClassVar[str] = "recompute_stats"
    relative_action: bool = False
    chunk_size: int = 50
    exclude_joints: tuple[str, ...] = ("gripper",)
    """Joints whose action stays absolute, by a part of their name."""
    workers: int = 0


@dataclass(frozen=True)
class RemoveUnusedFrames:
    """Saving does this anyway. This is for datasets that need nothing else."""

    kind: ClassVar[str] = "remove_unused_frames"


Operation = (
    Merge | Split | RemoveFeatures | Reencode | ImagesToVideo | RecomputeStats | RemoveUnusedFrames
)

IN_PLACE = (RemoveFeatures, Reencode, RecomputeStats, RemoveUnusedFrames)
"""These may replace the dataset; the others always make new ones."""


def to_json(operation: Operation) -> dict[str, Any]:
    if isinstance(operation, Merge):
        return {"kind": operation.kind, "others": [str(path) for path in operation.others]}
    return {"kind": operation.kind, **asdict(operation)}


def from_json(raw: Mapping[str, Any]) -> Operation:
    values = {key: value for key, value in raw.items() if key != "kind"}
    match raw["kind"]:
        case Merge.kind:
            return Merge(tuple(Path(path) for path in values["others"]))
        case Split.kind:
            return Split({name: tuple(part) for name, part in values["parts"].items()})
        case RemoveFeatures.kind:
            return RemoveFeatures(tuple(values["names"]))
        case Reencode.kind:
            return Reencode(Encoder(**values["encoder"]), values["workers"])
        case ImagesToVideo.kind:
            return ImagesToVideo(Encoder(**values["encoder"]), values["workers"])
        case RecomputeStats.kind:
            return RecomputeStats(**{**values, "exclude_joints": tuple(values["exclude_joints"])})
        case RemoveUnusedFrames.kind:
            return RemoveUnusedFrames()
        case kind:
            raise OperationError(f"unknown operation {kind!r}")


# --- splitting

_NAME = re.compile(r"[A-Za-z][\w-]*")
_RANGE = re.compile(r"(\d+)(?:-(\d+))?")
_SHARE = re.compile(r"(\d*\.\d+|\d+(?:\.\d+)?%|1\.0*)")


def parse_split(text: str, episodes: Sequence[int]) -> Split:
    """Read ``train 0.8, val 0.2`` or ``train 0-39, val 40-44 47``.

    ``episodes`` are the numbers of those that are kept. Numbers refer to them as they are
    shown; shares count them in order.
    """
    shares: dict[str, float] = {}
    numbers: dict[str, list[int]] = {}
    name: str | None = None
    for token in re.split(r"[\s,;:=]+", text.strip()):
        if not token:
            continue
        if _NAME.fullmatch(token):
            if token in numbers:
                raise OperationError(f"{token} is named twice")
            name = token
            numbers[name] = []
        elif name is None:
            raise OperationError("start with a name, such as: train 0.8, val 0.2")
        elif _SHARE.fullmatch(token):
            if name in shares:
                raise OperationError(f"{name} has two shares")
            shares[name] = float(token[:-1]) / 100 if token.endswith("%") else float(token)
        elif found := _RANGE.fullmatch(token):
            first, last = int(found[1]), int(found[2] or found[1])
            if last < first:
                raise OperationError(f"{token} runs backwards")
            numbers[name].extend(range(first, last + 1))
        else:
            raise OperationError(f"cannot read {token!r}")
    if not numbers:
        raise OperationError("name at least one part, such as: train 0.8, val 0.2")
    if shares:
        if any(numbers.values()) or shares.keys() != numbers.keys():
            raise OperationError("give every part a share, or every part episode numbers")
        return Split(_share_out(shares, episodes))
    return Split(_pick(numbers, episodes))


def episode_ranges(numbers: Sequence[int]) -> list[str]:
    """``0-3``, ``5`` and ``7-9``, as ``parse_split`` reads them. They have to be in order."""
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][1] + 1:
            groups[-1][1] = number
        else:
            groups.append([number, number])
    return [f"{a}-{b}" if a != b else f"{a}" for a, b in groups]


def _share_out(shares: Mapping[str, float], episodes: Sequence[int]) -> dict[str, tuple[int, ...]]:
    """The way LeRobot does it: in order, nobody empty, what is left goes to the last."""
    if sum(shares.values()) > 1.0 + 1e-9:
        raise OperationError("the shares add up to more than 1")
    if any(share <= 0 for share in shares.values()):
        raise OperationError("a share has to be more than 0")
    if len(episodes) < len(shares):
        raise OperationError(f"{len(episodes)} episode(s) cannot fill {len(shares)} parts")
    counts = {name: int(len(episodes) * share) for name, share in shares.items()}
    counts[list(shares)[-1]] += len(episodes) - sum(counts.values())
    for name in shares:
        if counts[name] == 0:
            counts[max(shares, key=lambda other: counts[other])] -= 1
            counts[name] = 1
    parts, start = {}, 0
    for name, count in counts.items():
        parts[name] = tuple(episodes[start : start + count])
        start += count
    return parts


def _pick(
    numbers: Mapping[str, Sequence[int]], episodes: Sequence[int]
) -> dict[str, tuple[int, ...]]:
    kept, taken = set(episodes), dict[int, str]()
    parts = {}
    for name, wanted in numbers.items():
        for episode in wanted:
            if episode in taken:
                raise OperationError(f"episode {episode} is in {taken[episode]} and in {name}")
            if episode > max(episodes):
                raise OperationError(f"there is no episode {episode}")
            taken[episode] = name
        # Episodes that are marked for deletion are left out of ranges quietly.
        parts[name] = tuple(sorted(e for e in wanted if e in kept))
        if not parts[name]:
            raise OperationError(f"{name} has no episodes")
    return parts


# --- does it fit this dataset?


def why_not_mergeable(first: Dataset, info: Mapping[str, Any]) -> str | None:
    """Why a dataset with this ``info.json`` cannot be added to ``first``; None if it can."""
    if not str(info.get("codebase_version", "")).startswith("v3."):
        return f"format {info.get('codebase_version', 'unknown')}"
    if float(info["fps"]) != first.fps:
        return f"{info['fps']:g} fps, not {first.fps:g}"
    if info.get("robot_type") != first.info.get("robot_type"):
        return f"robot {info.get('robot_type')}, not {first.info.get('robot_type')}"
    mine, theirs = first.info["features"], info["features"]
    if missing := sorted(mine.keys() - theirs.keys()):
        return f"no {_some(missing)}"
    if extra := sorted(theirs.keys() - mine.keys()):
        return f"also has {_some(extra)}"
    for key in mine:
        one, other = _comparable(mine[key]), _comparable(theirs[key])
        for part in sorted(one.keys() | other.keys()):
            if one.get(part) != other.get(part):
                name = key.removeprefix("observation.images.")
                if part in ("video.codec", "video.pix_fmt"):
                    return f"{name} is {other.get(part)}, not {one.get(part)}: encode one again"
                return f"other {part.removeprefix('video.')} of {name}"
    return None


ENCODER_SETTINGS = ("g", "crf", "preset", "fast_decode", "extra_options", "video_backend")


def _comparable(feature: Mapping[str, Any]) -> dict[str, Any]:
    """What LeRobot compares: everything but the settings of the video encoder."""
    info = dict(feature.get("info") or feature.get("video_info") or {})
    for name in ENCODER_SETTINGS:
        info.pop(f"video.{name}", None)
    depth = info.pop("video.is_depth_map", False) or info.pop("is_depth_map", False)
    rest = {k: v for k, v in feature.items() if k not in ("info", "video_info")}
    return {**rest, **info, "is_depth_map": bool(depth)}


def _some(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{names[0]} and {len(names) - 1} more"


def check(operation: Operation, dataset: Dataset) -> None:
    """Raise when LeRobot would refuse, before any work is done."""
    match operation:
        case Merge(others):
            if not others:
                raise OperationError("choose at least one other dataset")
            for path in others:
                if reason := why_not_mergeable(dataset, Dataset.open(path).info):
                    raise OperationError(f"{path.name} does not fit: {reason}")
        case Split(parts):
            if not parts or not all(parts.values()):
                raise OperationError("every part needs an episode")
        case RemoveFeatures(names):
            if not names:
                raise OperationError("choose at least one feature")
            for name in names:
                if name in REQUIRED_FEATURES:
                    raise OperationError(f"{name} cannot be removed: LeRobot needs it")
                if name not in dataset.features:
                    raise OperationError(f"there is no feature {name}")
        case Reencode() | RemoveUnusedFrames():
            if not any(f.dtype == "video" for f in dataset.features.values()):
                raise OperationError("this dataset has no video")
        case ImagesToVideo():
            kinds = {f.dtype for f in dataset.features.values() if f.is_visual}
            if kinds != {"image"}:
                raise OperationError("only for datasets whose cameras are all stored as images")
        case RecomputeStats():
            if operation.relative_action and operation.chunk_size < 1:
                raise OperationError("the chunk size has to be at least 1")
