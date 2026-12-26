"""Read a LeRobot v3.0 dataset with PyArrow alone, without importing LeRobot (or torch)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.parquet as pq

from lazylerobot.remote.files import RemotePath, address_of, readable

FloatArray = npt.NDArray[np.float64]

INFO = "meta/info.json"
STATS = "meta/stats.json"
TASKS = "meta/tasks.parquet"
EPISODES_DIR = "meta/episodes"
SUPPORTED_VERSION = "v3."
EPISODE_COLUMNS = {"tasks", "meta/episodes/chunk_index", "meta/episodes/file_index"}


class DatasetError(Exception):
    """The directory is not a dataset this program can read."""


@dataclass(frozen=True)
class Feature:
    key: str
    dtype: str
    shape: tuple[int, ...]
    names: tuple[str, ...]

    @property
    def is_visual(self) -> bool:
        return self.dtype in ("video", "image")

    @property
    def is_plottable(self) -> bool:
        return self.dtype.startswith(("float", "int", "bool")) and len(self.shape) <= 1

    @property
    def size(self) -> int:
        return self.shape[0] if self.shape else 1


@dataclass(frozen=True)
class VideoSlice:
    """The part of a shared video file that one episode occupies."""

    path: Path
    start: float
    end: float


@dataclass(frozen=True)
class Episode:
    index: int
    length: int
    task: str
    data_path: Path
    videos: Mapping[str, VideoSlice]


@dataclass(frozen=True)
class Channel:
    """One dimension of a numeric feature, such as a joint of ``observation.state``."""

    feature: str
    dim: int
    label: str


@dataclass(frozen=True)
class EncodedImages:
    """The pictures of one camera in an episode, as they are stored. There can be hundreds of
    megabytes of them, so each is taken out of the table when it is asked for."""

    root: Path
    cells: pa.ChunkedArray
    order: npt.NDArray[np.int64]
    """Where in the table each frame is."""

    def read(self, frame: int) -> bytes:
        cell: dict[str, Any] = self.cells[int(self.order[frame])].as_py()
        data: bytes | None = cell.get("bytes")
        return data if data else (self.root / str(cell["path"])).read_bytes()


def _flatten_names(names: object, size: int) -> tuple[str, ...]:
    if isinstance(names, dict):
        names = [n for group in names.values() if isinstance(group, list) for n in group]
    if isinstance(names, list) and len(names) == size:
        return tuple(str(n) for n in names)
    return tuple(str(i) for i in range(size))


@dataclass
class Dataset:
    root: Path
    info: dict[str, Any]
    features: dict[str, Feature]
    episodes: list[Episode]
    tasks: list[str]
    stats: dict[str, Any] = field(repr=False)
    is_complete: bool = True
    """False when ``meta/episodes`` lacks something that LeRobot needs to edit the dataset.
    LeRobot itself leaves it out when it converts images to video."""

    @classmethod
    def open(cls, root: str | Path) -> Dataset:
        path = root if isinstance(root, RemotePath) else Path(root).expanduser()
        path = path.resolve()
        info_path = path / INFO
        if not info_path.is_file():
            raise DatasetError(f"{address_of(path)} is not a LeRobot dataset (no {INFO})")
        try:
            info: dict[str, Any] = json.loads(info_path.read_text())
        except json.JSONDecodeError as error:
            raise DatasetError(f"{address_of(info_path)} is not valid JSON: {error}") from error
        version = str(info.get("codebase_version", ""))
        if not version.startswith(SUPPORTED_VERSION):
            raise DatasetError(
                f"{address_of(path)} has format {version or 'unknown'}; only v3.0 is supported. "
                "Convert it first with LeRobot's convert_dataset_v21_to_v30."
            )
        features = {k: cls._feature(k, v) for k, v in info["features"].items()}
        stats_path = path / STATS
        episodes, is_complete = cls._read_episodes(path, info, features)
        return cls(
            root=path,
            info=info,
            features=features,
            episodes=episodes,
            tasks=cls._read_tasks(path),
            stats=json.loads(stats_path.read_text()) if stats_path.is_file() else {},
            is_complete=is_complete,
        )

    @staticmethod
    def _feature(key: str, raw: Mapping[str, Any]) -> Feature:
        shape = tuple(int(n) for n in raw.get("shape", ()))
        size = shape[0] if len(shape) == 1 else 1
        return Feature(key, str(raw["dtype"]), shape, _flatten_names(raw.get("names"), size))

    @staticmethod
    def _read_tasks(root: Path) -> list[str]:
        path = root / TASKS
        if not path.is_file():
            return []
        rows = pq.read_table(readable(path)).to_pylist()
        rows.sort(key=lambda row: row["task_index"])
        # LeRobot stores the text as the pandas index, whose column name has varied.
        text = next((k for k in (rows[0] if rows else {}) if k != "task_index"), None)
        return [str(row[text]) for row in rows] if text else []

    @staticmethod
    def _read_episodes(
        root: Path, info: Mapping[str, Any], features: Mapping[str, Feature]
    ) -> tuple[list[Episode], bool]:
        """The episodes, and whether all files describe them completely."""

        def read(path: Path) -> tuple[list[dict[str, Any]], bool]:
            with pq.ParquetFile(readable(path)) as file:  # opened once: the statistics make it slow
                wanted = [n for n in file.schema_arrow.names if not n.startswith("stats/")]
                return file.read(columns=wanted).to_pylist(), EPISODE_COLUMNS <= set(wanted)

        cameras = [k for k, f in features.items() if f.dtype == "video"]
        with ThreadPoolExecutor(8) as threads:  # what is not here is mostly waited for
            parts = list(threads.map(read, sorted((root / EPISODES_DIR).glob("*/*.parquet"))))
        rows = [row for part, _ in parts for row in part]
        is_complete = all(complete for _, complete in parts)
        rows.sort(key=lambda row: row["episode_index"])
        if [row["episode_index"] for row in rows] != list(range(len(rows))):
            raise DatasetError(f"{address_of(root)}: episode indices are not 0..{len(rows) - 1}")
        if not rows:
            raise DatasetError(f"{address_of(root)} has no episodes")
        if any(not row.get("tasks") for row in rows):  # as LeRobot's conversion leaves them
            found = Dataset._tasks_in_data(root)
            for row in rows:
                row["tasks"] = row.get("tasks") or [found.get(row["episode_index"], "")]

        def video(row: Mapping[str, Any], key: str) -> VideoSlice:
            relative = str(info["video_path"]).format(
                video_key=key,
                chunk_index=row[f"videos/{key}/chunk_index"],
                file_index=row[f"videos/{key}/file_index"],
            )
            start = float(row[f"videos/{key}/from_timestamp"])
            return VideoSlice(root / relative, start, float(row[f"videos/{key}/to_timestamp"]))

        episodes = [
            Episode(
                index=int(row["episode_index"]),
                length=int(row["length"]),
                task=str(row["tasks"][0]) if row.get("tasks") else "",
                data_path=root
                / str(info["data_path"]).format(
                    chunk_index=row["data/chunk_index"], file_index=row["data/file_index"]
                ),
                videos={key: video(row, key) for key in cameras},
            )
            for row in rows
        ]
        return episodes, is_complete

    @staticmethod
    def _tasks_in_data(root: Path) -> dict[int, str]:
        """The task of each episode, from the data itself."""
        tasks = Dataset._read_tasks(root)
        found: dict[int, str] = {}
        for path in sorted((root / "data").glob("*/*.parquet")):
            table = pq.read_table(readable(path), columns=["episode_index", "task_index"])
            episodes, numbers = (column.to_pylist() for column in table.columns)
            for index, task in dict(zip(episodes, numbers, strict=True)).items():
                found[index] = tasks[task] if task < len(tasks) else ""
        return found

    @property
    def name(self) -> str:
        return self.root.name

    @property
    def fps(self) -> float:
        return float(self.info["fps"])

    @property
    def total_frames(self) -> int:
        return sum(episode.length for episode in self.episodes)

    @cached_property
    def cameras(self) -> list[str]:
        return [key for key, feature in self.features.items() if feature.is_visual]

    @cached_property
    def channels(self) -> list[Channel]:
        """Every curve that can be drawn: state and action first, then the rest."""
        skip = {"timestamp", "frame_index", "episode_index", "index", "task_index"}
        keys = [k for k, f in self.features.items() if f.is_plottable and k not in skip]
        first = [k for k in ("observation.state", "action") if k in keys]
        rest = [k for k in keys if k not in first]
        return [
            Channel(key, dim, self._label(key, dim))
            for key in first + rest
            for dim in range(self.features[key].size)
        ]

    def _label(self, key: str, dim: int) -> str:
        feature = self.features[key]
        short = {"observation.state": "state", "action": "action"}.get(key, key)
        return short if feature.size == 1 else f"{short}/{feature.names[dim]}"

    def default_channels(self, limit: int = 6) -> list[Channel]:
        """Grippers tell best where to cut; without any, the first few dimensions."""
        main = "observation.state" if "observation.state" in self.features else "action"
        own = [c for c in self.channels if c.feature == main] or self.channels
        grippers = [c for c in own if "grip" in c.label.lower()]
        return (grippers or own)[:limit]

    def read_columns(self, episode: Episode, keys: Iterable[str]) -> dict[str, FloatArray]:
        """Numeric features of one episode as ``(frames, dimensions)`` arrays."""
        keys = list(dict.fromkeys(keys))
        if not keys:
            return {}
        table = pq.read_table(
            readable(episode.data_path),
            columns=[*keys, "frame_index"],
            filters=[("episode_index", "=", episode.index)],
        ).sort_by("frame_index")
        if table.num_rows != episode.length:
            raise DatasetError(
                f"episode {episode.index}: {episode.length} frames listed, "
                f"{table.num_rows} rows in {episode.data_path.name}"
            )
        return {
            key: np.asarray(table.column(key).to_pylist(), dtype=np.float64).reshape(
                table.num_rows, -1
            )
            for key in keys
        }

    def read_encoded_images(self, episode: Episode, key: str) -> EncodedImages:
        """The encoded pictures of a camera stored as images rather than video."""
        table = pq.read_table(
            readable(episode.data_path),
            columns=[key, "frame_index"],
            filters=[("episode_index", "=", episode.index)],
        )
        order = np.argsort(table.column("frame_index").to_numpy(), kind="stable")
        return EncodedImages(self.root, table.column(key), order)

    def value_range(self, channel: Channel) -> tuple[float, float] | None:
        """The channel's range over the whole dataset, so that curves share one scale."""
        entry = self.stats.get(channel.feature, {})
        try:
            low, high = entry["min"], entry["max"]
            if isinstance(low, list):
                low, high = low[channel.dim], high[channel.dim]
            return float(low), float(high)
        except (KeyError, IndexError, TypeError):
            return None

    def fingerprint(self) -> str:
        """Changes when the dataset is recorded into, or edited by something else."""
        stat = (self.root / INFO).stat()
        return f"{len(self.episodes)}:{self.total_frames}:{stat.st_mtime_ns}"
