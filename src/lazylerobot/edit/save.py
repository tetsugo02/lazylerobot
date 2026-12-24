"""Save staged edits as a new dataset, check it, and only then put it in place.

The source is never written to. Saving runs in its own process (``python -m
lazylerobot.edit.save``): it imports torch, and what LeRobot and FFmpeg print would
otherwise land on the screen of the TUI. Progress is reported as JSON lines.
"""

from __future__ import annotations

import filecmp
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit.session import EpisodeEdit, edits_from_json, edits_to_json
from lazylerobot.edit.trim import trim_dataset
from lazylerobot.plugins import PLUGINS, KeptEpisode

Report = Callable[[str], None]

SCRATCH = ("images", "roboloom_spool", ".cache")
"""Leftovers of recording at the top of a dataset, which are not part of it."""

MAX_REENCODED_DIFFERENCE = 0.1
"""Mean absolute difference (of 1.0) tolerated for a frame that LeRobot re-encoded."""


class SaveError(Exception):
    """Nothing was changed; the message says why."""


@dataclass(frozen=True)
class SaveResult:
    path: Path
    backup: Path | None
    episodes: int
    frames: int
    not_carried_over: list[str] = field(default_factory=list)


def plan(dataset: Dataset, edits: Mapping[int, EpisodeEdit]) -> list[KeptEpisode]:
    kept: list[KeptEpisode] = []
    for episode in dataset.episodes:
        edit = edits.get(episode.index, EpisodeEdit())
        if edit.deleted:
            continue
        start, end = edit.kept(episode.length)
        changed = edit.task if edit.task is not None and edit.task != episode.task else None
        kept.append(
            KeptEpisode(
                episode.index, len(kept), start, end, edit.is_trimmed(episode.length), changed
            )
        )
    if not kept:
        raise SaveError("every episode is marked for deletion; keep at least one")
    return kept


def is_replaceable(root: Path) -> bool:
    """Datasets in the Hugging Face cache are links into a store and must not be swapped."""
    return "snapshots" not in root.parts and os.access(root.parent, os.W_OK)


def backup_path(root: Path) -> Path:
    return root.parent / "_backup" / f"{root.name}_{time.strftime('%Y%m%d_%H%M%S')}"


def save(
    root: Path,
    edits: Mapping[int, EpisodeEdit],
    target: Path | None = None,
    report: Report = lambda _: None,
) -> SaveResult:
    """Write the edited dataset to ``target``, or in place of ``root`` when it is None."""
    if not backend.is_available():
        raise SaveError(backend.INSTALL_HINT)
    dataset = Dataset.open(root)
    root = dataset.root
    fingerprint = dataset.fingerprint()
    kept = plan(dataset, edits)
    if target is None:
        if not is_replaceable(root):
            raise SaveError(f"{root} cannot be replaced; save under another name instead")
    else:
        target = target.expanduser().resolve()
        if target.exists():
            raise SaveError(f"{target} already exists")
        if target.is_relative_to(root):
            raise SaveError("the new dataset cannot be inside the old one")
    destination = root if target is None else target
    destination.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix=f".{destination.name}.saving-", dir=destination.parent
    ) as scratch:
        built = Path(scratch) / destination.name
        left_out = _build(dataset, kept, built, report)
        report("Checking the result against the original")
        _verify(dataset, kept, built)
        if Dataset.open(root).fingerprint() != fingerprint:
            raise SaveError("the dataset changed while it was being saved; nothing was replaced")
        backup = None
        if target is None:
            report("Replacing the dataset")
            backup = backup_path(root)
            _swap(root, built, backup)
        else:
            built.rename(target)
    frames = sum(episode.end - episode.start for episode in kept)
    return SaveResult(destination, backup, len(kept), frames, left_out)


def _swap(root: Path, built: Path, backup: Path) -> None:
    backup.parent.mkdir(parents=True, exist_ok=True)
    root.rename(backup)
    try:
        built.rename(root)
    except OSError:
        backup.rename(root)
        raise


def _build(dataset: Dataset, kept: list[KeptEpisode], built: Path, report: Report) -> list[str]:
    root = dataset.root
    deleted = sorted({e.index for e in dataset.episodes} - {k.source for k in kept})
    if deleted:
        report(f"Deleting {len(deleted)} episode(s) with LeRobot")
        backend.delete_episodes(root, built, deleted)
    else:
        report("Copying the dataset")
        shutil.copytree(
            root,
            built,
            ignore=lambda folder, names: (
                [n for n in names if n in SCRATCH] if Path(folder) == root else []
            ),
        )

    tasks = {k.index: k.task for k in kept if k.task is not None}
    if tasks:
        report(f"Changing the task of {len(tasks)} episode(s) with LeRobot")
        backend.change_tasks(built, tasks)

    ranges = {k.index: (k.start, k.end) for k in kept if k.trimmed}
    if ranges:
        report(f"Trimming {len(ranges)} episode(s)")
        trim_dataset(built, ranges, backend.feature_stats, backend.aggregate_stats)

    for plugin in PLUGINS:
        if plugin.detect(root):
            report(f"Carrying over the files of {plugin.name}")
            plugin.carry_over(root, built, kept)
    return _left_out(root, built)


def _left_out(root: Path, built: Path) -> list[str]:
    """What the source has besides data and video, and the result lacks."""
    names = [p.name for p in root.iterdir() if p.name not in ("data", "videos", "meta")]
    names += [f"meta/{p.name}" for p in (root / "meta").iterdir()]
    return sorted(name for name in names if not (built / name).exists())


def _verify(dataset: Dataset, kept: list[KeptEpisode], built: Path) -> None:
    """Load both with LeRobot and compare the first and last frame of every episode."""
    result = Dataset.open(built)
    lengths = [k.end - k.start for k in kept]
    if [e.length for e in result.episodes] != lengths:
        raise SaveError("check failed: the episode lengths are not the expected ones")
    before, after = backend.open_dataset(dataset.root), backend.open_dataset(built)
    if len(after) != sum(lengths):
        raise SaveError(f"check failed: LeRobot reads {len(after)} frames, not {sum(lengths)}")

    first_before = np.cumsum([0, *(e.length for e in dataset.episodes)])
    first_after = np.cumsum([0, *lengths])
    skipped = {"index", "episode_index", "frame_index", "timestamp", "task_index", "task"}
    for episode, length in zip(kept, lengths, strict=True):
        task = dataset.episodes[episode.source].task if episode.task is None else episode.task
        old_videos = dataset.episodes[episode.source].videos
        new_videos = result.episodes[episode.index].videos
        copied = {
            key
            for key, video in new_videos.items()
            if filecmp.cmp(old_videos[key].path, video.path, shallow=False)
        }
        for offset in (0, length - 1):
            where = f"episode {episode.source}, frame {episode.start + offset}"
            source = int(first_before[episode.source]) + episode.start + offset
            old = backend.read_frame(before, source)
            new = backend.read_frame(after, int(first_after[episode.index]) + offset)
            if (int(new["episode_index"]), int(new["frame_index"])) != (episode.index, offset):
                raise SaveError(f"check failed: {where} is numbered wrongly")
            if new["task"] != task:
                raise SaveError(f"check failed: {where} has the task {new['task']!r}")
            for key in old.keys() - skipped:
                if key in new_videos and key not in copied:
                    _compare_reencoded(before, source, key, old[key], new[key], where)
                elif not _same(old[key], new[key]):
                    raise SaveError(f"check failed: {where} differs in {key}")


def _same(old: object, new: object) -> bool:
    if isinstance(old, np.ndarray) and isinstance(new, np.ndarray):
        return np.array_equal(old, new, equal_nan=old.dtype.kind == "f")
    return bool(old == new)


def _compare_reencoded(before: Any, source: int, key: str, old: Any, new: Any, where: str) -> None:
    # LeRobot re-encodes a video file when only some of its episodes are deleted. The
    # frame must then still be close to its original, and closer than its neighbours are.
    difference = float(np.abs(old - new).mean())
    if difference > MAX_REENCODED_DIFFERENCE:
        raise SaveError(f"check failed: {where} shows another picture in {key}")
    episode = int(backend.read_frame(before, source)["episode_index"])
    for neighbour in (source - 1, source + 1):
        if not 0 <= neighbour < len(before):
            continue
        other = backend.read_frame(before, neighbour)
        if int(other["episode_index"]) != episode:
            continue
        shift = float(np.abs(other[key] - new).mean())
        moved = float(np.abs(other[key] - old).mean())
        if shift < difference and moved > difference:
            raise SaveError(f"check failed: {where} is off by a frame in {key}")


def run_in_subprocess(
    root: Path, edits: Mapping[int, EpisodeEdit], target: Path | None, log: Path
) -> Iterator[str | SaveResult]:
    """Save in a child process: yields progress messages, then the result."""
    request = {
        "root": str(root),
        "target": None if target is None else str(target),
        "edits": edits_to_json(edits),
    }
    environment = {**os.environ, "CUDA_VISIBLE_DEVICES": "", "TQDM_DISABLE": "1"}
    log.parent.mkdir(parents=True, exist_ok=True)
    with (
        log.open("w") as errors,
        subprocess.Popen(
            [sys.executable, "-m", "lazylerobot.edit.save"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            env=environment,
        ) as process,
    ):
        assert process.stdin is not None and process.stdout is not None
        process.stdin.write(json.dumps(request))
        process.stdin.close()
        finished = False
        for line in process.stdout:
            message = json.loads(line)
            if "error" in message:
                raise SaveError(message["error"])
            if "progress" in message:
                yield str(message["progress"])
                continue
            finished = True
            yield SaveResult(
                Path(message["path"]),
                Path(message["backup"]) if message["backup"] else None,
                message["episodes"],
                message["frames"],
                message["not_carried_over"],
            )
    if not finished:
        raise SaveError(f"saving stopped unexpectedly; see {log}")


def _main() -> int:
    # The messages get a private copy of stdout; whatever libraries print goes to the log.
    with os.fdopen(os.dup(1), "w", buffering=1) as messages:
        os.dup2(2, 1)

        def send(**message: object) -> None:
            messages.write(json.dumps(message) + "\n")

        request = json.load(sys.stdin)
        target = request["target"]
        try:
            result = save(
                Path(request["root"]),
                edits_from_json(request["edits"]),
                Path(target) if target else None,
                lambda text: send(progress=text),
            )
        except Exception as error:
            import traceback

            traceback.print_exc()
            send(error=str(error) or type(error).__name__)
            return 1
        send(
            path=str(result.path),
            backup=str(result.backup) if result.backup else None,
            episodes=result.episodes,
            frames=result.frames,
            not_carried_over=result.not_carried_over,
        )
        return 0


if __name__ == "__main__":
    sys.exit(_main())
