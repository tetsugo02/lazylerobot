"""Everything that calls LeRobot, so that its changes are felt in one place only."""

from __future__ import annotations

import importlib.util
import json
import shutil
import threading
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from lazylerobot.dataset.reader import STATS, Dataset
from lazylerobot.edit.operations import Encoder, RecomputeStats
from lazylerobot.edit.trim import Stats, restore_episode_columns
from lazylerobot.media.encode import encode_again, signature

INSTALL_HINT = "Saving needs LeRobot: pip install 'lazylerobot[lerobot]'"


def is_available() -> bool:
    return all(importlib.util.find_spec(name) for name in ("lerobot", "torch", "datasets"))


def download(repo_id: str, commit: str, report: Callable[[str], None]) -> Path:
    """Get a dataset from the Hub, unless it is here already. It goes to where LeRobot itself
    keeps what it downloads, so that nobody has to do that again."""
    from huggingface_hub import snapshot_download
    from lerobot.utils.constants import HF_LEROBOT_HUB_CACHE

    folder = Path(HF_LEROBOT_HUB_CACHE)
    what: dict[str, Any] = {"repo_type": "dataset", "revision": commit, "cache_dir": folder}
    files = snapshot_download(repo_id, dry_run=True, **what)
    missing = sum(file.file_size or 0 for file in files if file.will_download)
    if missing:
        folder.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(folder).free
        if free < missing * 1.05:
            raise OSError(
                f"not enough space in {folder} to download {repo_id}: "
                f"{missing / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free"
            )
        what["tqdm_class"] = _progress(missing, report)
    return Path(snapshot_download(repo_id, **what))


def _progress(size: int, report: Callable[[str], None]) -> type:
    """A progress bar for ``huggingface_hub`` that is not drawn. Instead it says every second how
    much has arrived."""
    from tqdm import tqdm

    lock, arrived = threading.Lock(), Counter[str]()
    said = time.monotonic()

    def say() -> None:
        # There is one bar for what has come through the network, and one for what is on the
        # disk. Which one is ahead depends on how the Hub sends it.
        done = min(size, max(arrived.values(), default=0))
        report(f"Downloading: {done / 1e6:.0f} of {size / 1e6:.0f} MB")

    class Bar(tqdm):  # type: ignore[misc]
        def __init__(self, *arguments: Any, name: object = None, **options: Any) -> None:
            super().__init__(*arguments, **{**options, "disable": True})
            self._about = str(options.get("desc")) if options.get("unit") == "B" else ""

        def update(self, count: float | None = 1) -> None:
            nonlocal said
            with lock:
                if self._about:
                    arrived[self._about] += int(count or 0)
                if time.monotonic() - said >= 1:
                    said = time.monotonic()
                    say()

    say()
    return Bar


def open_dataset(root: Path) -> Any:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    return LeRobotDataset(root.name, root=root)


def delete_episodes(source: Path, target: Path, episodes: list[int]) -> None:
    """Write a copy of ``source`` without ``episodes``. The others are numbered from 0."""
    from lerobot.datasets.dataset_tools import delete_episodes as delete

    delete(open_dataset(source), episodes, output_dir=target, repo_id=source.name)


def change_tasks(root: Path, tasks: Mapping[int, str]) -> None:
    from lerobot.datasets.dataset_tools import modify_tasks

    modify_tasks(open_dataset(root), episode_tasks=dict(tasks))


def merge(sources: Sequence[Path], target: Path) -> None:
    from lerobot.datasets.dataset_tools import merge_datasets

    merge_datasets(
        [open_dataset(s) for s in sources],
        target.name,
        output_dir=target,
        concatenate_videos=_joinable(sources),
    )


def _joinable(sources: Sequence[Path]) -> bool:
    """Whether the videos of each camera were all encoded alike.

    LeRobot joins them as they are when it packs them into larger files. That breaks their
    timing when they differ. It can keep one file for each source file instead.
    """
    kinds: dict[str, set[tuple[object, ...]]] = {}
    for root in sources:
        for episode in Dataset.open(root).episodes:
            for camera, video in episode.videos.items():
                kinds.setdefault(camera, set()).add(signature(video.path))
    return all(len(signatures) == 1 for signatures in kinds.values())


def split(source: Path, target: Path, parts: Mapping[str, Sequence[int]]) -> None:
    """Write a dataset for each part, into a directory of its name below ``target``."""
    from lerobot.datasets.dataset_tools import split_dataset

    split_dataset(open_dataset(source), {n: list(p) for n, p in parts.items()}, output_dir=target)


def remove_features(source: Path, target: Path, names: Sequence[str]) -> None:
    from lerobot.datasets.dataset_tools import remove_feature

    remove_feature(open_dataset(source), list(names), output_dir=target, repo_id=target.name)


def reencode(root: Path, encoder: Encoder, workers: int) -> None:
    """Encode the videos of ``root`` again, in place. Depth maps are left alone."""
    from unittest.mock import patch

    from lerobot.configs.video import RGBEncoderConfig
    from lerobot.datasets import dataset_tools

    # All but the encoding itself is LeRobot's: see encode_again for the reason.
    with patch.object(dataset_tools, "_reencode_video_worker", encode_again):
        dataset_tools.reencode_dataset(
            open_dataset(root),
            rgb_encoder=RGBEncoderConfig(**encoder.options()),
            num_workers=workers,
        )


def encoder_of(feature: Mapping[str, Any]) -> Any:
    """The settings with which the videos of a feature were encoded, as LeRobot reads them."""
    from lerobot.configs.video import encoder_config_from_video_info

    return encoder_config_from_video_info(feature.get("info"))


def images_to_video(source: Path, target: Path, encoder: Encoder, workers: int) -> None:
    from lerobot.configs.video import RGBEncoderConfig
    from lerobot.datasets.dataset_tools import convert_image_to_video_dataset

    convert_image_to_video_dataset(
        open_dataset(source),
        output_dir=target,
        repo_id=target.name,
        rgb_encoder=RGBEncoderConfig(**encoder.options()),
        num_workers=workers,
    )
    # LeRobot drops the statistics of the pictures, although they hardly change, and the
    # tasks and the statistics of each episode.
    old, path = Dataset.open(source).stats, target / STATS
    path.write_text(json.dumps({**old, **json.loads(path.read_text())}, indent=4))
    restore_episode_columns(source, target)


def recompute_stats(root: Path, options: RecomputeStats) -> None:
    """Compute ``meta/stats.json`` of ``root`` again, in place.

    Those of the pictures stay as they are: LeRobot (0.7.1) has an option for them, but it
    does nothing yet.
    """
    from lerobot.datasets.dataset_tools import recompute_stats as recompute

    recompute(
        open_dataset(root),
        relative_action=options.relative_action,
        relative_exclude_joints=list(options.exclude_joints),
        chunk_size=options.chunk_size,
        num_workers=options.workers,
    )


HUB_FILES = ["data/**", "videos/**", "meta/**"]
"""Only the dataset itself, not what else lies in its directory."""


def push_to_hub(root: Path, repo_id: str, private: bool, license: str | None) -> None:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    LeRobotDataset(repo_id, root=root).push_to_hub(
        private=private, license=license, allow_patterns=HUB_FILES
    )


def hub_account() -> str | None:
    """The name of the account that is logged in to the Hugging Face Hub, if there is one."""
    from huggingface_hub import get_token, whoami

    return str(whoami()["name"]) if get_token() else None


def hub_visibility(repo_id: str) -> str | None:
    """``private`` or ``PUBLIC`` for a dataset on the Hub, None when there is none."""
    from huggingface_hub import dataset_info
    from huggingface_hub.errors import RepositoryNotFoundError

    try:
        return "private" if dataset_info(repo_id).private else "PUBLIC"
    except RepositoryNotFoundError:
        return None


def feature_stats(array: npt.NDArray[Any]) -> dict[str, npt.NDArray[Any]]:
    from lerobot.datasets.compute_stats import get_feature_stats

    result: dict[str, npt.NDArray[Any]] = get_feature_stats(array, axis=0, keepdims=array.ndim == 1)
    return result


def aggregate_stats(stats: list[Stats]) -> Stats:
    from lerobot.datasets.compute_stats import aggregate_stats as aggregate

    result: Stats = aggregate(stats)
    return result


def read_frame(dataset: Any, index: int) -> dict[str, Any]:
    """One frame as LeRobot hands it to training: tensors as arrays, text as it is."""
    item = dataset[index]
    return {k: np.asarray(v) if hasattr(v, "numpy") else v for k, v in item.items()}
