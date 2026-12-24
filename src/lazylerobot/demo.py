"""A small synthetic v3.0 dataset: for trying the program out, and for its tests."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import av
import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.parquet as pq
from PIL import Image, ImageDraw

FPS = 30
JOINTS = ("shoulder", "elbow", "wrist", "left_gripper", "right_gripper")
CAMERAS: dict[str, tuple[int, int]] = {
    "observation.images.front": (240, 320),
    "observation.images.wrist": (192, 144),
}
TASKS = ("pick up the cube", "stack the cubes")
QUANTILES = (0.01, 0.10, 0.50, 0.90, 0.99)


def _joints(length: int, seed: int) -> npt.NDArray[np.float32]:
    phase = np.linspace(0, 1, length)[:, None]
    speed = np.array([1.0, 1.7, 2.3])
    arm = np.sin(2 * np.pi * speed * phase + seed)
    left = 1 / (1 + np.exp((phase - 0.35) * 40))
    right = 1 / (1 + np.exp((phase - 0.65) * 40))
    return np.concatenate([arm, left, right], axis=1).astype(np.float32)


def _picture(
    size: tuple[int, int], joints: npt.NDArray[np.float32], frame: int, length: int, episode: int
) -> npt.NDArray[np.uint8]:
    height, width = size
    image = Image.new("RGB", (width, height), (32, 36, 48 + 20 * (episode % 4)))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, int(height * 0.8), width, height), fill=(96, 72, 48))
    x = width * (0.5 + 0.35 * float(joints[0]))
    y = height * (0.45 + 0.25 * float(joints[1]))
    grip = 4 + 14 * float(joints[3])
    draw.line((width / 2, 0, x, y), fill=(200, 200, 210), width=8)
    draw.rectangle((x - grip - 5, y, x - grip, y + 28), fill=(240, 160, 60))
    draw.rectangle((x + grip, y, x + grip + 5, y + 28), fill=(240, 160, 60))
    draw.rectangle((x - 9, y + 16, x + 9, y + 34), fill=(70, 170, 220))
    draw.rectangle((0, 0, width * (frame + 1) / length, 6), fill=(90, 220, 120))
    draw.text((6, 12), f"episode {episode}  frame {frame}", fill=(255, 255, 255))
    return np.asarray(image, dtype=np.uint8)


def _array_stats(array: npt.NDArray[Any]) -> dict[str, list[Any]]:
    values = array.reshape(len(array), -1).astype(np.float64)
    stats: dict[str, list[Any]] = {
        "min": values.min(0).tolist(),
        "max": values.max(0).tolist(),
        "mean": values.mean(0).tolist(),
        "std": values.std(0).tolist(),
        "count": [len(array)],
    }
    for quantile in QUANTILES:
        stats[f"q{round(quantile * 100):02d}"] = np.quantile(values, quantile, axis=0).tolist()
    return stats


def _picture_stats(frames: Sequence[npt.NDArray[np.uint8]]) -> dict[str, list[Any]]:
    pixels = np.stack(frames[:: max(1, len(frames) // 8)]).reshape(-1, 3) / 255
    stats = _array_stats(pixels)
    nested = {k: [[[v]] for v in values] for k, values in stats.items() if k != "count"}
    return {**nested, "count": [len(frames)]}


def _write_video(path: Path, frames: Sequence[npt.NDArray[np.uint8]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    height, width, _ = frames[0].shape
    with av.open(str(path), "w") as container:
        stream = container.add_stream("libx264", rate=FPS, options={"crf": "20", "g": "2"})
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = width, height, "yuv420p"
        for frame in frames:
            container.mux(stream.encode(av.VideoFrame.from_ndarray(frame, format="rgb24")))
        container.mux(stream.encode())


def _write_tasks(path: Path) -> None:
    columns = [
        {"name": "task_index", "field_name": "task_index", "pandas_type": "int64"},
        {"name": "task", "field_name": "task", "pandas_type": "unicode"},
    ]
    types = {"task_index": "int64", "task": "object"}
    pandas = {
        "index_columns": ["task"],
        "column_indexes": [],
        "columns": [{**c, "numpy_type": types[c["name"]], "metadata": None} for c in columns],
    }
    table = pa.table({"task_index": range(len(TASKS)), "task": list(TASKS)})
    pq.write_table(table.replace_schema_metadata({"pandas": json.dumps(pandas)}), path)


def create(
    root: Path,
    lengths: Sequence[int] = (150, 210, 120),
    per_file: int = 1,
    with_done: bool = False,
) -> Path:
    """Write a dataset with one episode per entry of ``lengths``, ``per_file`` to a file.

    ``with_done`` adds ``next.done``, a boolean, as simulated datasets often have it.
    """
    if root.exists():
        raise FileExistsError(f"{root} already exists")
    (root / "meta/episodes/chunk-000").mkdir(parents=True)
    (root / "data/chunk-000").mkdir(parents=True)

    size = len(JOINTS)
    features: dict[str, dict[str, Any]] = {
        key: {"dtype": "float32", "shape": [size], "names": list(JOINTS)}
        for key in ("observation.state", "action")
    }
    for key, (height, width) in CAMERAS.items():
        features[key] = {
            "dtype": "video",
            "shape": [height, width, 3],
            "names": ["height", "width", "channels"],
            "info": {
                "video.height": height,
                "video.width": width,
                "video.codec": "h264",
                "video.pix_fmt": "yuv420p",
                "video.fps": FPS,
                "video.channels": 3,
                "has_audio": False,
                "video.g": 2,
                "video.crf": 20,
            },
        }
    integers = ("frame_index", "episode_index", "index", "task_index")
    features["timestamp"] = {"dtype": "float32", "shape": [1], "names": None}
    features |= {key: {"dtype": "int64", "shape": [1], "names": None} for key in integers}

    if with_done:
        features["next.done"] = {"dtype": "bool", "shape": [1], "names": None}

    rows: list[dict[str, Any]] = []
    vector = pa.list_(pa.float32())
    first_row = 0
    for file_index in range(0, (len(lengths) + per_file - 1) // per_file):
        videos: dict[str, list[npt.NDArray[np.uint8]]] = {key: [] for key in CAMERAS}
        tables = []
        for episode in range(file_index * per_file, min(len(lengths), (file_index + 1) * per_file)):
            length = lengths[episode]
            state = _joints(length, episode)
            action = np.concatenate([state[1:], state[-1:]])
            columns: dict[str, npt.NDArray[Any]] = {
                "observation.state": state,
                "action": action,
                "timestamp": (np.arange(length) / FPS).astype(np.float32),
                "frame_index": np.arange(length),
                "episode_index": np.full(length, episode),
                "index": np.arange(first_row, first_row + length),
                "task_index": np.full(length, episode % len(TASKS)),
            }
            if with_done:
                columns["next.done"] = np.arange(length) == length - 1
            tables.append(
                pa.table(
                    {
                        k: pa.array(v.tolist(), vector) if v.ndim == 2 else pa.array(v)
                        for k, v in columns.items()
                    }
                )
            )
            row: dict[str, Any] = {
                "episode_index": episode,
                "tasks": [TASKS[episode % len(TASKS)]],
                "length": length,
                "data/chunk_index": 0,
                "data/file_index": file_index,
                "dataset_from_index": first_row,
                "dataset_to_index": first_row + length,
                "meta/episodes/chunk_index": 0,
                "meta/episodes/file_index": 0,
            }
            stats = {key: _array_stats(array) for key, array in columns.items()}
            if with_done:  # LeRobot keeps the least and the greatest as booleans
                stats["next.done"] |= {"min": [length < 2], "max": [True]}
            for key, picture_size in CAMERAS.items():
                pictures = [
                    _picture(picture_size, state[i], i, length, episode) for i in range(length)
                ]
                begin = len(videos[key]) / FPS
                videos[key].extend(pictures)
                row[f"videos/{key}/chunk_index"] = 0
                row[f"videos/{key}/file_index"] = file_index
                row[f"videos/{key}/from_timestamp"] = begin
                row[f"videos/{key}/to_timestamp"] = begin + length / FPS
                stats[key] = _picture_stats(pictures)
            for key, entry in stats.items():
                row |= {f"stats/{key}/{name}": value for name, value in entry.items()}
            rows.append(row)
            first_row += length
        name = f"chunk-000/file-{file_index:03d}"
        pq.write_table(pa.concat_tables(tables), root / f"data/{name}.parquet")
        for key, frames in videos.items():
            _write_video(root / f"videos/{key}/{name}.mp4", frames)

    pq.write_table(pa.Table.from_pylist(rows), root / "meta/episodes/chunk-000/file-000.parquet")
    _write_tasks(root / "meta/tasks.parquet")
    info = {
        "codebase_version": "v3.0",
        "robot_type": "synthetic",
        "fps": FPS,
        "total_episodes": len(lengths),
        "total_frames": first_row,
        "total_tasks": len(TASKS),
        "chunks_size": 1000,
        "data_files_size_in_mb": 100,
        "video_files_size_in_mb": 200,
        "splits": {"train": f"0:{len(lengths)}"},
        "data_path": "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet",
        "video_path": "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4",
        "features": features,
    }
    (root / "meta/info.json").write_text(json.dumps(info, indent=4))
    joined = {key: _merge_stats(rows, key) for key in features}
    (root / "meta/stats.json").write_text(json.dumps(joined, indent=4))
    return root


def _merge_stats(rows: Sequence[dict[str, Any]], key: str) -> dict[str, Any]:
    """Roughly what LeRobot aggregates: enough for a dataset that only has to be shown."""
    counts = np.array([row[f"stats/{key}/count"][0] for row in rows])

    def column(name: str) -> npt.NDArray[np.float64]:
        return np.array([row[f"stats/{key}/{name}"] for row in rows], dtype=np.float64)

    merged: dict[str, Any] = {
        "min": column("min").min(0).tolist(),
        "max": column("max").max(0).tolist(),
        "count": [int(counts.sum())],
    }
    for name in ("mean", "std", *(f"q{round(q * 100):02d}" for q in QUANTILES)):
        merged[name] = np.average(column(name), axis=0, weights=counts).tolist()
    return merged
