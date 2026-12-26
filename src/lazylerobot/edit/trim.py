"""Trim episodes of a v3.0 dataset in place.

An episode is a run of rows in a shared parquet file and a time window in shared video
files. Trimming drops rows and narrows the window. The frames outside of it are still in the
video then, for everyone to see who gets the file: ``remove_unused_frames`` takes them out.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.parquet as pq

from lazylerobot.dataset.reader import EPISODES_DIR, INFO, STATS, Dataset
from lazylerobot.media import cut

Stats = dict[str, dict[str, npt.NDArray[Any]]]
FeatureStats = Callable[[npt.NDArray[Any]], dict[str, npt.NDArray[Any]]]
AggregateStats = Callable[[list[Stats]], Stats]


def _replace(path: Path, write: Callable[[Path], None]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    write(temporary)
    temporary.replace(path)


def _set_column(table: pa.Table, name: str, values: npt.NDArray[Any]) -> pa.Table:
    position = table.schema.get_field_index(name)
    declared = table.schema.field(position)
    return table.set_column(position, declared, pa.array(values).cast(declared.type))


def _numeric(table: pa.Table, features: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    arrays = {}
    for key in table.schema.names:
        dtype = str(features.get(key, {}).get("dtype", ""))
        if dtype.startswith(("float", "int", "uint", "bool")):
            arrays[key] = np.asarray(table.column(key).to_pylist())
    return arrays


def trim_dataset(
    root: Path,
    ranges: Mapping[int, tuple[int, int]],
    feature_stats: FeatureStats,
    aggregate: AggregateStats,
) -> bool:
    """Keep frames ``[start, end)`` of the given episodes and bring all metadata in line.

    Statistics of the numeric features are computed again for the trimmed episodes. Those
    of the pictures are kept: they are estimated from a sample of frames anyway. Returns
    False when the dataset has no statistics for each episode, so that ``stats.json`` could
    not be brought in line.
    """
    info: dict[str, Any] = json.loads((root / INFO).read_text())
    fps = float(info["fps"])
    features: dict[str, dict[str, Any]] = info["features"]
    cameras = [key for key, feature in features.items() if feature["dtype"] == "video"]

    meta_files = sorted((root / EPISODES_DIR).glob("*/*.parquet"))
    schemas = {path: pq.read_schema(path) for path in meta_files}
    types = {name: s.field(name).type for s in schemas.values() for name in s.names}
    rows_of = {path: pq.read_table(path).to_pylist() for path in meta_files}
    rows = sorted((r for rs in rows_of.values() for r in rs), key=lambda r: r["episode_index"])

    first_row = 0
    by_file: dict[Path, list[dict[str, Any]]] = {}
    for row in rows:
        index, length = row["episode_index"], row["length"]
        start, end = ranges.get(index, (0, length))
        if not 0 <= start < end <= length:
            raise ValueError(f"episode {index}: cannot keep frames {start}..{end} of {length}")
        row["length"] = end - start
        row["dataset_from_index"] = first_row
        first_row += end - start
        row["dataset_to_index"] = first_row
        if index in ranges:
            for camera in cameras:
                begin = float(row[f"videos/{camera}/from_timestamp"]) + start / fps
                row[f"videos/{camera}/from_timestamp"] = begin
                row[f"videos/{camera}/to_timestamp"] = begin + (end - start) / fps
        relative = str(info["data_path"]).format(
            chunk_index=row["data/chunk_index"], file_index=row["data/file_index"]
        )
        by_file.setdefault(root / relative, []).append(row)

    for path, episodes in by_file.items():
        source = pq.read_table(path)
        pieces = []
        for row in episodes:
            index, length = row["episode_index"], row["length"]
            mask = pa.compute.equal(source.column("episode_index"), index)
            piece = source.filter(mask).sort_by("frame_index")
            start, end = ranges.get(index, (0, length))
            piece = piece.slice(start, end - start)
            if piece.num_rows != length:
                raise ValueError(f"episode {index}: expected {length} rows, got {piece.num_rows}")
            if index in ranges:
                piece = _set_column(piece, "frame_index", np.arange(length))
                piece = _set_column(piece, "timestamp", np.arange(length) / fps)
            begin = row["dataset_from_index"]
            piece = _set_column(piece, "index", np.arange(begin, begin + length))
            pieces.append(piece)
            if index in ranges:
                for key, array in _numeric(piece, features).items():
                    for name, value in feature_stats(array).items():
                        column = f"stats/{key}/{name}"
                        if column in row:
                            kind = types[column]
                            row[column] = _as_stored(np.asarray(value).tolist(), kind)
        table = pa.concat_tables(pieces)
        _replace(path, lambda target, table=table: pq.write_table(table, target))  # type: ignore[misc]

    for path, episode_rows in rows_of.items():
        table = pa.Table.from_pylist(episode_rows, schema=schemas[path])
        _replace(path, lambda target, table=table: pq.write_table(table, target))  # type: ignore[misc]

    info["total_frames"] = first_row
    _replace(root / INFO, lambda target: _write_json(target, info))

    per_episode = [_episode_stats(row, features) for row in rows]
    if not all(per_episode):
        return False
    merged = aggregate(per_episode)
    plain = {k: {s: np.asarray(v).tolist() for s, v in e.items()} for k, e in merged.items()}
    _replace(root / STATS, lambda target: _write_json(target, plain))
    return True


def used_frames(dataset: Dataset) -> dict[Path, list[cut.Range]]:
    """The frames of each video file that belong to an episode."""
    used: dict[Path, list[cut.Range]] = {}
    for episode in dataset.episodes:
        for video in episode.videos.values():
            begin = round(video.start * dataset.fps)
            used.setdefault(video.path, []).append((begin, begin + episode.length))
    return {path: cut.join(ranges) for path, ranges in used.items()}


def _length(ranges: Iterable[cut.Range]) -> int:
    return sum(end - begin for begin, end in ranges)


def unused_frames(dataset: Dataset) -> int:
    """How many frames the videos have that belong to no episode, such as trimmed ones."""
    used = used_frames(dataset)
    unused = sum(max(0, cut.count_frames(path) - _length(used[path])) for path in used)
    return unused + sum(cut.count_frames(path) for path in _strays(dataset, used))


def _strays(dataset: Dataset, used: Mapping[Path, object]) -> list[Path]:
    """Video files of the cameras in which no episode is."""
    cameras = [key for key, feature in dataset.features.items() if feature.dtype == "video"]
    files = [p for key in cameras for p in (dataset.root / "videos" / key).rglob("*.mp4")]
    return sorted(path for path in files if path not in used)


def remove_unused_frames(root: Path, encoder_for: Callable[[Mapping[str, Any]], Any]) -> int:
    """Take the frames that belong to no episode out of the video files, in place.

    ``encoder_for`` gives the encoder for a feature of ``info.json``: the few frames around a
    cut may have to be encoded again. Returns how many frames had to be left in, because their
    file is not built as expected.
    """
    dataset = Dataset.open(root)
    used = used_frames(dataset)
    for path in _strays(dataset, used):
        path.unlink()
    camera_of = {v.path: key for e in dataset.episodes for key, v in e.videos.items()}
    moved: dict[Path, list[cut.Range]] = {}
    left = 0
    for path, ranges in used.items():
        unused = cut.count_frames(path) - _length(ranges)
        if unused <= 0:
            continue
        encoder = encoder_for(dataset.info["features"][camera_of[path]])
        temporary = path.with_name(path.name + ".cutting.mp4")
        try:
            cut.keep_frames(path, temporary, ranges, dataset.fps, encoder)
        except cut.CannotCut as error:
            print(f"frames that belong to no episode are left: {error}", file=sys.stderr)
            temporary.unlink(missing_ok=True)
            left += unused
            continue
        temporary.replace(path)
        moved[path] = ranges
    if moved:
        _move_windows(dataset, moved)
    return left


def _move_windows(dataset: Dataset, moved: Mapping[Path, Sequence[cut.Range]]) -> None:
    """Say where the episodes are in videos of which only the given frames are left."""
    windows: dict[str, dict[int, tuple[float, float]]] = {}
    for episode in dataset.episodes:
        for camera, video in episode.videos.items():
            if video.path not in moved:
                continue
            old = round(video.start * dataset.fps)
            before = [(begin, min(end, old)) for begin, end in moved[video.path] if begin < old]
            new = _length(before)
            window = new / dataset.fps, (new + episode.length) / dataset.fps
            windows.setdefault(camera, {})[episode.index] = window
    for path in sorted((dataset.root / EPISODES_DIR).glob("*/*.parquet")):
        table = pq.read_table(path)
        episodes = table.column("episode_index").to_pylist()
        for camera, of_camera in windows.items():
            for side, name in enumerate(("from_timestamp", "to_timestamp")):
                column = f"videos/{camera}/{name}"
                values = table.column(column).to_pylist()
                for at, index in enumerate(episodes):
                    if index in of_camera:
                        values[at] = of_camera[index][side]
                table = _set_column(table, column, np.array(values))
        _replace(path, lambda new, table=table: pq.write_table(table, new))  # type: ignore[misc]


def restore_episode_columns(source: Path, target: Path) -> None:
    """Give the episodes of ``target`` what those of ``source`` have and they lack."""

    def read(root: Path) -> dict[Path, pa.Table]:
        return {p: pq.read_table(p) for p in sorted((root / EPISODES_DIR).glob("*/*.parquet"))}

    old = pa.concat_tables(read(source).values(), promote_options="default")
    position = {index: n for n, index in enumerate(old.column("episode_index").to_pylist())}
    for path, table in read(target).items():
        rows = old.take([position[i] for i in table.column("episode_index").to_pylist()])
        for name in old.schema.names:
            if name not in table.schema.names and name.startswith(("tasks", "stats/")):
                table = table.append_column(old.schema.field(name), rows.column(name))
        _replace(path, lambda new, table=table: pq.write_table(table, new))  # type: ignore[misc]


def _as_stored(value: Any, kind: pa.DataType) -> Any:
    """The value as the column has it: the least of some booleans is a boolean there."""
    if isinstance(value, list):
        inner = kind.value_type if hasattr(kind, "value_type") else kind
        return [_as_stored(item, inner) for item in value]
    if pa.types.is_boolean(kind):
        return bool(value)
    return int(value) if pa.types.is_integer(kind) else value


def complete_episodes(root: Path, tasks: Mapping[int, str]) -> None:
    """Add what LeRobot needs to know of each episode, where it is missing: the task, and the
    file that describes the episode."""
    for path in sorted((root / EPISODES_DIR).glob("*/*.parquet")):
        table = pq.read_table(path)
        episodes = table.column("episode_index").to_pylist()
        chunk, file = (int(part.stem.rsplit("-", 1)[1]) for part in (path.parent, path))
        columns = {
            "tasks": pa.array([[tasks[index]] for index in episodes], pa.list_(pa.string())),
            "meta/episodes/chunk_index": pa.array([chunk] * len(episodes), pa.int64()),
            "meta/episodes/file_index": pa.array([file] * len(episodes), pa.int64()),
        }
        missing = [name for name in columns if name not in table.schema.names]
        for name in missing:
            table = table.append_column(name, columns[name])
        if missing:
            _replace(path, lambda new, table=table: pq.write_table(table, new))  # type: ignore[misc]


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=4, ensure_ascii=False))


def _episode_stats(row: Mapping[str, Any], features: Mapping[str, Mapping[str, Any]]) -> Stats:
    stats: Stats = {}
    for column, value in row.items():
        if not column.startswith("stats/") or value is None:
            continue
        key, name = column.removeprefix("stats/").rsplit("/", 1)
        if key not in features:
            continue
        array = np.asarray(value)
        if name == "count":
            array = array.reshape(1)
        elif features[key]["dtype"] in ("video", "image"):
            array = array.reshape(-1, 1, 1)
        stats.setdefault(key, {})[name] = array
    return stats
