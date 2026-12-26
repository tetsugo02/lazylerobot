"""Compare a finished dataset with what it was made from, frame by frame, with LeRobot."""

from __future__ import annotations

import filecmp
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset, VideoSlice
from lazylerobot.edit.trim import unused_frames
from lazylerobot.media.cut import CannotCut, Packets, read_packets
from lazylerobot.plugins.base import KeptEpisode

MAX_REENCODED_DIFFERENCE = 0.1
"""Mean absolute difference (of 1.0) tolerated for a frame that was encoded again."""

NOISE = 0.01
"""Below this, a single frame that was encoded again says nothing about its neighbours."""

NUMBERING = {"index", "episode_index", "frame_index", "timestamp", "task_index", "task"}


class CheckFailed(Exception):
    pass


class _Opened:
    """A dataset as LeRobot sees it."""

    def __init__(self, dataset: Dataset) -> None:
        self.dataset = dataset
        self.frames = backend.open_dataset(dataset.root)
        self.first = np.cumsum([0, *(e.length for e in dataset.episodes)])

    def read(self, episode: int, frame: int) -> dict[str, Any]:
        return backend.read_frame(self.frames, int(self.first[episode]) + frame)


def verify(
    sources: Mapping[Path, Dataset],
    kept: Sequence[KeptEpisode],
    built: Path,
    removed: frozenset[str] = frozenset(),
    unused: int = 0,
) -> None:
    """Check the first and the last frame of every episode against where it came from.

    Where a video was cut, the frames next to the ones that were encoded again are checked too.
    ``unused`` is how many frames may be in the videos that belong to no episode.
    """
    result = Dataset.open(built)
    lengths = [k.end - k.start for k in kept]
    if [e.length for e in result.episodes] != lengths:
        raise CheckFailed("the episode lengths are not the expected ones")
    expected = set(sources[kept[0].dataset].features) - removed
    if set(result.features) != expected:
        wrong = sorted(set(result.features) ^ expected)
        raise CheckFailed(f"the features are not the expected ones: {', '.join(wrong)}")
    after = _Opened(result)
    if len(after.frames) != sum(lengths):
        raise CheckFailed(f"LeRobot reads {len(after.frames)} frames, not {sum(lengths)}")

    if (found := unused_frames(result)) > unused:
        raise CheckFailed(f"{found} frames in the videos belong to no episode")

    reencoded, copies = _Reencoded(), _Copies()
    before = {root: _Opened(dataset) for root, dataset in sources.items()}
    for episode, length in zip(kept, lengths, strict=True):
        origin = before[episode.dataset]
        recorded = origin.dataset.episodes[episode.source]
        task = recorded.task if episode.task is None else episode.task
        new_videos = result.episodes[episode.index].videos
        copied = {
            key: copies.between(
                (recorded.videos[key], episode.start, origin.dataset.fps),
                (video, 0, result.fps),
                length,
            )
            for key, video in new_videos.items()
            if key in recorded.videos
        }
        for offset in sorted({0, length - 1}.union(*(c.edges() for c in copied.values()))):
            frame = episode.start + offset
            where = f"episode {episode.source} of {origin.dataset.name}, frame {frame}"
            old = origin.read(episode.source, frame)
            new = after.read(episode.index, offset)
            if (int(new["episode_index"]), int(new["frame_index"])) != (episode.index, offset):
                raise CheckFailed(f"{where} is numbered wrongly")
            if new["task"] != task:
                raise CheckFailed(f"{where} has the task {new['task']!r}")
            for key in old.keys() - NUMBERING - removed:
                if _same(old[key], new[key]):
                    continue
                if key not in new_videos or (key in copied and copied[key].has(offset)):
                    raise CheckFailed(f"{where} differs in {key}")
                reencoded.compare(origin, episode.source, frame, key, old[key], new[key], where)
    reencoded.finish()


def _same(old: object, new: object) -> bool:
    if isinstance(old, np.ndarray) and isinstance(new, np.ndarray):
        return np.array_equal(old, new, equal_nan=old.dtype.kind == "f")
    return bool(old == new)


Place = tuple[VideoSlice, int, float]
"""Where frames begin: a slice of a video, the first frame in it, and the frame rate."""


class _Copied:
    """Which frames of an episode are copies of what was recorded, so that they have to be
    exactly the same."""

    def __init__(self, old: tuple[Packets, int], new: tuple[Packets, int], length: int) -> None:
        self._old, self._new, self._length = old, new, length

    def has(self, offset: int) -> bool:
        (old, old_first), (new, new_first) = self._old, self._new
        return old.needed(old_first + offset) == new.needed(new_first + offset)

    def edges(self) -> set[int]:
        """The outermost copied frames, when there are others before or behind them."""
        copied = (n for n in range(self._length) if self.has(n))
        first = next(copied, None)
        if first is None:
            return set()
        return {first, next(n for n in reversed(range(self._length)) if self.has(n))}


class _AllOrNothing(_Copied):
    """For files that are not built as expected: they are the same, or nothing is known."""

    def __init__(self, same: bool) -> None:
        self._same = same

    def has(self, offset: int) -> bool:
        return self._same

    def edges(self) -> set[int]:
        return set()


class _Copies:
    def __init__(self) -> None:
        self._packets: dict[Path, Packets] = {}

    def _read(self, path: Path, fps: float) -> Packets:
        if path not in self._packets:
            self._packets[path] = read_packets(path, fps)
        return self._packets[path]

    def between(self, old: Place, new: Place, length: int) -> _Copied:
        try:
            one, other = (
                (self._read(video.path, fps), round(video.start * fps) + first)
                for video, first, fps in (old, new)
            )
        except CannotCut:
            return _AllOrNothing(filecmp.cmp(old[0].path, new[0].path, shallow=False))
        for packets, first in (one, other):
            if first + length > len(packets):
                raise CheckFailed("an episode reaches beyond the end of its video")
        return _Copied(one, other, length)


class _Reencoded:
    """Checks frames that were encoded again: they are close to their originals, and the
    frames before and after do not fit better.

    In a still scene neighbours differ less than encoding does, so that a single frame proves
    little. That is why it has to fit much worse, or many of them somewhat worse.
    """

    def __init__(self) -> None:
        self._own = {-1: 0.0, 1: 0.0}
        self._other = {-1: 0.0, 1: 0.0}

    def compare(
        self, origin: _Opened, episode: int, frame: int, key: str, old: Any, new: Any, where: str
    ) -> None:
        difference = float(np.abs(old - new).mean())
        if difference > MAX_REENCODED_DIFFERENCE:
            raise CheckFailed(f"{where} shows another picture in {key}")
        for step in (-1, 1):
            if not 0 <= frame + step < origin.dataset.episodes[episode].length:
                continue
            neighbour = float(np.abs(origin.read(episode, frame + step)[key] - new).mean())
            if difference > NOISE and neighbour < 0.5 * difference:
                raise CheckFailed(f"{where} is off by a frame in {key}")
            self._own[step] += difference
            self._other[step] += neighbour

    def finish(self) -> None:
        for step in (-1, 1):
            if self._other[step] < 0.8 * self._own[step]:
                raise CheckFailed("the videos are off by a frame")
