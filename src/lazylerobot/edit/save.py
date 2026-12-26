"""Make a new dataset from an old one, check it, and only then put it in place.

The source is never written to.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit.session import EpisodeEdit, edits_from_json, edits_to_json
from lazylerobot.edit.trim import (
    complete_episodes,
    remove_unused_frames,
    trim_dataset,
    unused_frames,
)
from lazylerobot.edit.verify import CheckFailed, verify
from lazylerobot.edit.worker import LEFTOVERS, Cancelled, SaveError, Task, Unsure
from lazylerobot.plugins import PLUGINS, KeptEpisode
from lazylerobot.remote.files import connection_of

__all__ = ["Cancelled", "SaveError", "SaveResult", "SaveTask", "Unsure", "save"]

Report = Callable[[str], None]

SCRATCH = ("images", "roboloom_spool", ".cache")
"""Leftovers of recording at the top of a dataset, which are not part of it."""


@dataclass(frozen=True)
class Part:
    """One dataset that was made. A split makes several."""

    path: Path
    episodes: int
    frames: int


@dataclass(frozen=True)
class SaveResult:
    path: Path
    """The new dataset, or the directory that holds the parts of a split."""
    backup: Path | None
    parts: tuple[Part, ...]
    not_carried_over: list[str] = field(default_factory=list)
    unused_frames: int = 0
    """Frames that belong to no episode, but could not be taken out of the videos."""

    @property
    def episodes(self) -> int:
        return sum(part.episodes for part in self.parts)

    @property
    def frames(self) -> int:
        return sum(part.frames for part in self.parts)


@dataclass(frozen=True)
class _Output:
    built: Path
    kept: list[KeptEpisode]


def plan(dataset: Dataset, edits: Mapping[int, EpisodeEdit]) -> list[KeptEpisode]:
    kept: list[KeptEpisode] = []
    for episode in dataset.episodes:
        edit = edits.get(episode.index, EpisodeEdit())
        if edit.deleted:
            continue
        start, end = edit.kept(episode.length)
        changed = edit.task if edit.task is not None and edit.task != episode.task else None
        trimmed = edit.is_trimmed(episode.length)
        kept.append(
            KeptEpisode(dataset.root, episode.index, len(kept), start, end, trimmed, changed)
        )
    if not kept:
        raise SaveError("every episode is marked for deletion; keep at least one")
    return kept


def is_replaceable(root: Path) -> bool:
    """Datasets in the Hugging Face cache are links into a store and must not be swapped."""
    return "snapshots" not in root.parts and os.access(root.parent, os.W_OK)


def backup_path(root: Path) -> Path:
    return root.parent / "_backup" / f"{root.name}_{time.strftime('%Y%m%d_%H%M%S')}"


def size_on_disk(root: Path) -> int:
    """Bytes of the dataset itself, without what recording left behind."""
    total = 0
    for folder, folders, files in os.walk(root):
        if Path(folder) == root:
            folders[:] = [name for name in folders if name not in SCRATCH]
        total += sum(os.stat(os.path.join(folder, name)).st_size for name in files)
    return total


def save(
    root: Path,
    edits: Mapping[int, EpisodeEdit],
    target: Path | None = None,
    report: Report = lambda _: None,
    operation: ops.Operation | None = None,
    scratch: Path | None = None,
    before_placing: Callable[[], None] = lambda: None,
) -> SaveResult:
    """Apply the edits, then the operation, and write the result to ``target``.

    Without a target the dataset is replaced. ``before_placing`` is called when everything
    has been built and checked; if it raises, nothing changes.
    """
    if not backend.is_available():
        raise SaveError(backend.INSTALL_HINT)
    dataset = Dataset.open(root)
    root = dataset.root
    kept = plan(dataset, edits)
    try:
        if operation is not None:
            ops.check(operation, dataset)
    except ops.OperationError as error:
        raise SaveError(str(error)) from error
    others = [Dataset.open(p) for p in operation.others] if isinstance(operation, ops.Merge) else []
    sources = {d.root: d for d in [dataset, *others]}
    fingerprints = {path: d.fingerprint() for path, d in sources.items()}

    destination = _destination(root, target, operation)
    for path in sources:
        if target is not None and destination.is_relative_to(path):
            raise SaveError("the new dataset cannot be inside an old one")
    destination.parent.mkdir(parents=True, exist_ok=True)
    _check_space(list(sources), destination.parent, copies=2 if edits and operation else 1)

    work = scratch or scratch_path(destination)
    work.mkdir()
    # LeRobot puts whole videos into temporary files. Here there is room, and they go away
    # with the rest when the work is stopped.
    usual, tempfile.tempdir = tempfile.tempdir, str(work)
    try:
        outputs = _make(dataset, kept, operation, others, work, destination.name, report)
        left_out: set[str] = set()
        unused = {output.built: _remove_unused_frames(output.built, report) for output in outputs}
        for output in outputs:
            _carry_over(output, report)
            left_out.update(*(_left_out(path, output.built) for path in _origins(output)))
        report("Checking the result against the original")
        removed = frozenset(operation.names if isinstance(operation, ops.RemoveFeatures) else ())
        for output in outputs:
            verify(sources, output.kept, output.built, removed, unused[output.built])
        for path, fingerprint in fingerprints.items():
            if Dataset.open(path).fingerprint() != fingerprint:
                raise SaveError(f"{path.name} changed in the meantime; nothing was replaced")
        before_placing()
        backup = None
        finished = work / destination.name
        if target is None:
            report("Replacing the dataset")
            backup = backup_path(root)
            _swap(root, finished, backup)
        else:
            finished.rename(destination)
    except CheckFailed as error:
        raise SaveError(f"check failed: {error}") from error
    finally:
        tempfile.tempdir = usual
        shutil.rmtree(work, ignore_errors=True)

    parts = tuple(
        Part(
            destination / output.built.relative_to(finished),
            len(output.kept),
            sum(k.end - k.start for k in output.kept),
        )
        for output in outputs
    )
    return SaveResult(destination, backup, parts, sorted(left_out), sum(unused.values()))


def _destination(root: Path, target: Path | None, operation: ops.Operation | None) -> Path:
    if target is None:
        if operation is not None and not isinstance(operation, ops.IN_PLACE):
            raise SaveError("this makes a new dataset: say where")
        if not is_replaceable(root):
            raise SaveError(f"{root} cannot be replaced; save under another name instead")
        return root
    target = target.expanduser().resolve()
    if target.exists():
        raise SaveError(f"{target} already exists")
    return target


def scratch_path(destination: Path) -> Path:
    """Beside the destination, so that putting the result in place is only a rename."""
    return destination.parent / f".{destination.name}.saving-{uuid.uuid4().hex[:8]}"


def _check_space(sources: Sequence[Path], where: Path, copies: int) -> None:
    needed = sum(size_on_disk(path) for path in sources) * copies
    free = shutil.disk_usage(where).free
    if free < needed * 1.05:
        raise SaveError(
            f"not enough space in {where}: about {needed / 1e9:.1f} GB needed, "
            f"{free / 1e9:.1f} GB free"
        )


def _origins(output: _Output) -> list[Path]:
    return list(dict.fromkeys(k.dataset for k in output.kept))


def _swap(root: Path, built: Path, backup: Path) -> None:
    backup.parent.mkdir(parents=True, exist_ok=True)
    root.rename(backup)
    try:
        built.rename(root)
    except OSError:
        backup.rename(root)
        raise


def _make(
    dataset: Dataset,
    kept: list[KeptEpisode],
    operation: ops.Operation | None,
    others: Sequence[Dataset],
    work: Path,
    name: str,
    report: Report,
) -> list[_Output]:
    """Build the result as ``work / name``."""
    built = work / name
    works_in_place = operation is None or isinstance(
        operation, ops.Reencode | ops.RecomputeStats | ops.RemoveUnusedFrames
    )
    changed = len(kept) < len(dataset.episodes) or any(k.trimmed or k.task for k in kept)
    if works_in_place:
        source = built
        _edit(dataset, kept, source, report)
    elif changed:
        source = work / "edited" / dataset.name
        _edit(dataset, kept, source, report)
    else:
        source = _complete(dataset, work)  # only read from: no need to copy it

    match operation:
        case None | ops.RemoveUnusedFrames():
            pass
        case ops.Reencode(encoder, workers):
            report(f"Encoding the videos again with {encoder.vcodec}")
            backend.reencode(source, encoder, workers)
        case ops.RecomputeStats():
            report("Computing the statistics")
            backend.recompute_stats(source, operation)
        case ops.RemoveFeatures(names):
            report(f"Removing {', '.join(names)}")
            backend.remove_features(source, built, names)
        case ops.ImagesToVideo(encoder, workers):
            report(f"Encoding the images as video with {encoder.vcodec}")
            backend.images_to_video(source, built, encoder, workers)
        case ops.Merge():
            report(f"Merging {len(others) + 1} datasets")
            backend.merge([source, *(_complete(d, work) for d in others)], built)
            for other in others:
                kept = kept + [
                    KeptEpisode(other.root, e.index, len(kept) + e.index, 0, e.length, False, None)
                    for e in other.episodes
                ]
        case ops.Split(parts):
            report(f"Splitting into {', '.join(parts)}")
            return _split(source, kept, parts, built)
    return [_Output(built, kept)]


def _split(
    source: Path, kept: list[KeptEpisode], parts: Mapping[str, tuple[int, ...]], built: Path
) -> list[_Output]:
    # The parts name episodes as they were before the edits.
    by_number = {k.source: k for k in kept}
    chosen = {
        name: [by_number[n] for n in sorted(numbers) if n in by_number]
        for name, numbers in parts.items()
    }
    for name, episodes in chosen.items():
        if not episodes:
            raise SaveError(f"{name} has no episodes left")
    backend.split(source, built, {n: [k.index for k in ks] for n, ks in chosen.items()})
    return [
        _Output(
            built / name,
            [
                KeptEpisode(k.dataset, k.source, index, k.start, k.end, k.trimmed, k.task)
                for index, k in enumerate(episodes)
            ],
        )
        for name, episodes in chosen.items()
    ]


def _edit(dataset: Dataset, kept: list[KeptEpisode], built: Path, report: Report) -> None:
    """Write a copy of the dataset with the edits of its episodes."""
    root = dataset.root
    built.parent.mkdir(parents=True, exist_ok=True)
    deleted = sorted({e.index for e in dataset.episodes} - {k.source for k in kept})
    if deleted:
        report(f"Deleting {len(deleted)} episode(s) with LeRobot")
        backend.delete_episodes(_complete(dataset, built.parent), built, deleted)
    else:
        report("Copying the dataset")
        _copy(root, built)
        if not dataset.is_complete:
            complete_episodes(built, _tasks(dataset))

    recorded = _tasks(dataset)
    tasks = {k.index: k.task for k in kept if k.task is not None}
    if tasks:
        report(f"Changing the task of {len(tasks)} episode(s) with LeRobot")
        # It insists on a task for every episode, also for those that never had one.
        tasks |= {k.index: "" for k in kept if k.index not in tasks and not recorded[k.source]}
        backend.change_tasks(built, tasks)

    ranges = {k.index: (k.start, k.end) for k in kept if k.trimmed}
    if ranges:
        report(f"Trimming {len(ranges)} episode(s)")
        if not trim_dataset(built, ranges, backend.feature_stats, backend.aggregate_stats):
            backend.recompute_stats(built, ops.RecomputeStats())
        _remove_unused_frames(built, report)


def _remove_unused_frames(root: Path, report: Report) -> int:
    if not unused_frames(Dataset.open(root)):
        return 0
    report("Taking the unused frames out of the videos")
    return remove_unused_frames(root, backend.encoder_of)


def _tasks(dataset: Dataset) -> dict[int, str]:
    return {episode.index: episode.task for episode in dataset.episodes}


def _complete(dataset: Dataset, work: Path) -> Path:
    """The dataset, or a stand-in with what LeRobot needs. That one has its own ``meta/``, and
    links to the data and the videos, which are only read."""
    if dataset.is_complete:
        return dataset.root
    stand_in = work / f"complete-{uuid.uuid4().hex[:8]}" / dataset.name
    shutil.copytree(dataset.root / "meta", stand_in / "meta")
    for name in ("data", "videos"):
        if (dataset.root / name).is_dir():
            (stand_in / name).symlink_to(dataset.root / name, target_is_directory=True)
    complete_episodes(stand_in, _tasks(dataset))
    return stand_in


def _copy(root: Path, target: Path) -> None:
    def leftovers(folder: str, names: list[str]) -> list[str]:
        return [name for name in names if name in SCRATCH] if Path(folder) == root else []

    shutil.copytree(root, target, ignore=leftovers)


def _carry_over(output: _Output, report: Report) -> None:
    for plugin in PLUGINS:
        sources = [path for path in _origins(output) if plugin.detect(path)]
        if sources:
            report(f"Carrying over the files of {plugin.name}")
            plugin.carry_over(sources, output.built, output.kept)


def _left_out(root: Path, built: Path) -> list[str]:
    """What the source has besides data and video, and the result lacks."""
    names = [p.name for p in root.iterdir() if p.name not in ("data", "videos", "meta")]
    names += [f"meta/{p.name}" for p in (root / "meta").iterdir()]
    return sorted(name for name in names if not (built / name).exists())


class SaveTask:
    """Save in a child process."""

    def __init__(
        self,
        root: Path,
        edits: Mapping[int, EpisodeEdit],
        target: Path | None,
        log: Path,
        operation: ops.Operation | None = None,
    ) -> None:
        scratch = None  # another computer knows better where things are, and cleans up itself
        if connection_of(root) is None:
            scratch = scratch_path((target or root).expanduser().resolve())
        self._path = Path if connection_of(root) is None else root.with_segments
        request = {
            "target": None if target is None else str(target),
            "edits": edits_to_json(edits),
            "operation": None if operation is None else ops.to_json(operation),
            "scratch": None if scratch is None else str(scratch),
        }
        self._task = Task("save", root, request, log, scratch)

    def cancel(self) -> bool:
        return self._task.cancel()

    def run(self) -> Iterator[str | SaveResult]:
        """Yields what is being done, then the result."""
        for message in self._task.messages():
            if "progress" in message:
                yield str(message["progress"])
            elif "done" in message:
                done, path = message["done"], self._path
                yield SaveResult(
                    path(done["path"]),
                    path(done["backup"]) if done["backup"] else None,
                    tuple(Part(path(p), e, f) for p, e, f in done["parts"]),
                    done["not_carried_over"],
                    done["unused_frames"],
                )


def _here(root: str, report: Report) -> Path:
    """The dataset on this computer. If it is on the Hub, it has to be fetched first."""
    if not root.startswith("hf://"):
        return Path(root)
    from lazylerobot.remote.hub import named

    if (found := named(root)) is None:
        raise SaveError(f"{root} is not a dataset")
    return backend.download(*found, report)


def perform(
    request: Mapping[str, Any], report: Report, wait_for_go: Callable[[], None]
) -> dict[str, Any]:
    """What the child process does."""
    root, operation = _here(request["root"], report), request["operation"]
    target = Path(request["target"]).expanduser() if request["target"] else None
    scratch = request["scratch"]
    LEFTOVERS.append(Path(scratch) if scratch else scratch_path((target or root).resolve()))
    result = save(
        root,
        edits_from_json(request["edits"]),
        target,
        report,
        None if operation is None else ops.from_json(operation),
        LEFTOVERS[-1],
        wait_for_go,
    )
    return {
        "path": str(result.path),
        "backup": str(result.backup) if result.backup else None,
        "parts": [(str(p.path), p.episodes, p.frames) for p in result.parts],
        "not_carried_over": result.not_carried_over,
        "unused_frames": result.unused_frames,
    }
