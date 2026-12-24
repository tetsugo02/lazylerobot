"""Everything that calls LeRobot, so that its changes are felt in one place only."""

from __future__ import annotations

import importlib.util
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from lazylerobot.edit.trim import Stats

INSTALL_HINT = "Saving needs LeRobot: pip install 'lazylerobot[lerobot]'"


def is_available() -> bool:
    return all(importlib.util.find_spec(name) for name in ("lerobot", "torch", "datasets"))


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
