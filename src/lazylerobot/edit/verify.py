"""Compare a finished dataset with what it was made from, frame by frame, with LeRobot."""

from __future__ import annotations

import filecmp
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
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
) -> None:
    """Check the first and the last frame of every episode against where it came from."""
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

    reencoded = _Reencoded()
    before = {root: _Opened(dataset) for root, dataset in sources.items()}
    for episode, length in zip(kept, lengths, strict=True):
        origin = before[episode.dataset]
        recorded = origin.dataset.episodes[episode.source]
        task = recorded.task if episode.task is None else episode.task
        new_videos = result.episodes[episode.index].videos
        copied = {
            key
            for key, video in new_videos.items()
            if key in recorded.videos
            and filecmp.cmp(recorded.videos[key].path, video.path, shallow=False)
        }
        for offset in (0, length - 1):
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
                if key not in new_videos or key in copied:
                    raise CheckFailed(f"{where} differs in {key}")
                reencoded.compare(origin, episode.source, frame, key, old[key], new[key], where)
    reencoded.finish()


def _same(old: object, new: object) -> bool:
    if isinstance(old, np.ndarray) and isinstance(new, np.ndarray):
        return np.array_equal(old, new, equal_nan=old.dtype.kind == "f")
    return bool(old == new)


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
