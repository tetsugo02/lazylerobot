"""The operations on whole datasets, checked by loading the results with LeRobot."""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import av
import numpy as np
import pyarrow.parquet as pq
import pytest
from conftest import LENGTHS
from test_save import digest

from lazylerobot import demo
from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit import save as saving
from lazylerobot.edit.session import EpisodeEdit

needs_lerobot = pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")

EDITS = {
    0: EpisodeEdit(start=5, end=30),
    1: EpisodeEdit(deleted=True),
    3: EpisodeEdit(start=10, task="a new task"),
}
H264 = ops.Encoder(vcodec="h264", crf=23, g=10)


@pytest.fixture(scope="session")
def second(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return demo.create(
        tmp_path_factory.mktemp("second") / "second", (35, 45), per_file=2, with_done=True
    )


def states(root: Path) -> list[np.ndarray[Any, Any]]:
    dataset = Dataset.open(root)
    key = "observation.state"
    return [dataset.read_columns(e, [key])[key] for e in dataset.episodes]


def edited(root: Path) -> list[np.ndarray[Any, Any]]:
    """What ``EDITS`` should make of the dataset."""
    old = states(root)
    return [old[0][5:30], old[2], old[3][10:]]


def assert_states(root: Path, expected: list[np.ndarray[Any, Any]]) -> None:
    actual = states(root)
    assert len(actual) == len(expected)
    for one, other in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(one, other)


def assert_stats_fit(root: Path) -> None:
    joined = np.concatenate(states(root))
    stats = Dataset.open(root).stats["observation.state"]
    np.testing.assert_allclose(stats["mean"], joined.mean(0), atol=1e-5)
    assert stats["count"] == [len(joined)]


@needs_lerobot
@pytest.mark.parametrize("edits", [{}, EDITS], ids=["plain", "edited"])
def test_merge(dataset: Path, second: Path, tmp_path: Path, edits: dict[int, EpisodeEdit]) -> None:
    before = digest(dataset), digest(second)
    third = Path(shutil.copytree(dataset, tmp_path / "third"))
    target = tmp_path / "merged"
    result = saving.save(dataset, edits, target, operation=ops.Merge((second, third)))
    assert (digest(dataset), digest(second)) == before
    mine = edited(dataset) if edits else states(dataset)
    assert_states(target, [*mine, *states(second), *states(third)])
    assert_stats_fit(target)
    assert result.episodes == len(mine) + 2 + 4
    if edits:
        tasks = [episode.task for episode in Dataset.open(target).episodes]
        assert tasks[2] == "a new task" and tasks[3] == demo.TASKS[0]


@needs_lerobot
@pytest.mark.parametrize("edits", [{}, EDITS], ids=["plain", "edited"])
def test_split_and_merge_back(dataset: Path, tmp_path: Path, edits: dict[int, EpisodeEdit]) -> None:
    before = digest(dataset)
    target = tmp_path / "parts"
    # Episode 1 is deleted by the edits; the numbers stay those of the original.
    operation = ops.Split({"train": (0, 1), "val": (2, 3)})
    result = saving.save(dataset, edits, target, operation=operation)
    assert digest(dataset) == before
    assert [p.path for p in result.parts] == [target / "train", target / "val"]
    mine = edited(dataset) if edits else states(dataset)
    cut = 1 if edits else 2
    assert_states(target / "train", mine[:cut])
    assert_states(target / "val", mine[cut:])
    assert_stats_fit(target / "val")

    back = tmp_path / "back"
    saving.save(target / "train", {}, back, operation=ops.Merge((target / "val",)))
    assert_states(back, mine)


@needs_lerobot
@pytest.mark.parametrize("new", [True, False], ids=["new", "replaced"])
def test_remove_features(dataset: Path, tmp_path: Path, new: bool) -> None:
    before, expected = digest(dataset), edited(dataset)
    names = ("action", "observation.images.wrist")
    result = saving.save(
        dataset, EDITS, tmp_path / "less" if new else None, operation=ops.RemoveFeatures(names)
    )
    assert digest(dataset if new else result.backup or dataset) == before
    less = Dataset.open(result.path)
    assert not set(names) & (less.features.keys() | less.stats.keys())
    assert less.cameras == ["observation.images.front"]
    assert not (result.path / "videos/observation.images.wrist").exists()
    assert_states(result.path, expected)


@needs_lerobot
def test_reencode(dataset: Path, tmp_path: Path) -> None:
    expected = edited(dataset)
    target = tmp_path / "small"
    saving.save(dataset, EDITS, target, operation=ops.Reencode(H264, workers=2))
    assert_states(target, expected)
    info = Dataset.open(target).info["features"]["observation.images.front"]["info"]
    assert (info["video.crf"], info["video.g"]) == (23, 10)
    with av.open(str(next(target.glob("videos/*front/*/*.mp4")))) as container:
        keys = [n for n, f in enumerate(container.decode(video=0)) if f.key_frame]
    assert keys[1] == 10


@needs_lerobot
@pytest.mark.parametrize("encoder", [H264, ops.Encoder()], ids=["h264", "av1"])
def test_the_check_notices_videos_that_were_encoded_a_frame_late(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoder: ops.Encoder
) -> None:
    def late(root: Path, encoder: ops.Encoder, workers: int) -> None:
        real(root, encoder, workers)
        path = next(root.glob("meta/episodes/*/*.parquet"))
        table = pq.read_table(path)
        for name in [n for n in table.schema.names if n.endswith("from_timestamp")]:
            moved = [value + 1 / 30 for value in table.column(name).to_pylist()]
            table = table.set_column(table.schema.get_field_index(name), name, [moved])
        pq.write_table(table, path)

    real = backend.reencode
    monkeypatch.setattr(backend, "reencode", late)
    edits = {i: EpisodeEdit(end=n - 5) for i, n in enumerate(LENGTHS)}  # room at the end
    # With a file for each episode, nothing is behind the last frame that could be shown.
    with pytest.raises(saving.SaveError, match=r"off by a frame|beyond the end of its video"):
        saving.save(dataset, edits, tmp_path / "late", operation=ops.Reencode(encoder))


@needs_lerobot
def test_recompute_stats(dataset: Path, tmp_path: Path) -> None:
    path = dataset / "meta/stats.json"
    stats = json.loads(path.read_text())
    right = stats["action"]["mean"]
    stats["action"]["mean"] = [123.0] * 5
    path.write_text(json.dumps(stats))
    saving.save(dataset, {}, tmp_path / "numbers", operation=ops.RecomputeStats())
    numbers = Dataset.open(tmp_path / "numbers").stats
    np.testing.assert_allclose(numbers["action"]["mean"], right, atol=1e-5)
    assert numbers["observation.images.front"] == stats["observation.images.front"]
    options = ops.RecomputeStats(relative_action=True, chunk_size=5)
    saving.save(dataset, {}, tmp_path / "all", operation=options)
    everything = Dataset.open(tmp_path / "all").stats
    assert everything["action"]["mean"][0] != pytest.approx(right[0], abs=1e-4)
    assert everything["action"]["mean"][3] == pytest.approx(right[3], abs=0.15)


def make_image_dataset(root: Path) -> Path:
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    numbers = {"dtype": "float32", "shape": (2,), "names": ["arm", "gripper"]}
    camera = {"dtype": "image", "shape": (96, 128, 3), "names": ["height", "width", "channels"]}
    features = {"observation.images.top": camera, "observation.state": numbers, "action": numbers}
    dataset = LeRobotDataset.create("images", 30, features, root=root, use_videos=False)
    for episode in range(3):
        for frame in range(20):
            picture = np.full((96, 128, 3), 40 * episode, np.uint8)
            picture[:, : 6 * frame + 6] = 200
            values = np.array([frame, episode], np.float32)
            numbers_now = {"observation.state": values, "action": values}
            dataset.add_frame({"observation.images.top": picture, **numbers_now, "task": "look"})
        dataset.save_episode()
    dataset.finalize()
    return root


@needs_lerobot
def test_images_to_video(tmp_path: Path) -> None:
    source = make_image_dataset(tmp_path / "images")
    target = tmp_path / "video"
    edits = {0: EpisodeEdit(deleted=True), 2: EpisodeEdit(start=4)}
    saving.save(source, edits, target, operation=ops.ImagesToVideo(H264))
    result = Dataset.open(target)
    assert result.features["observation.images.top"].dtype == "video"
    assert [e.length for e in result.episodes] == [20, 16]
    old = Dataset.open(source).stats["observation.images.top"]["mean"]
    np.testing.assert_allclose(result.stats["observation.images.top"]["mean"], old, atol=0.1)
    assert [e.task for e in result.episodes] == ["look", "look"]
    again = tmp_path / "again"
    saving.save(target, {0: EpisodeEdit(end=10)}, again)
    assert_stats_fit(again)


@needs_lerobot
def test_a_dataset_without_tasks_and_statistics_of_its_episodes(
    dataset: Path, tmp_path: Path
) -> None:
    """LeRobot itself leaves such datasets when it converts images to video."""
    tasks = [episode.task for episode in Dataset.open(dataset).episodes]
    path = next(dataset.glob("meta/episodes/*/*.parquet"))
    table = pq.read_table(path)
    gone = ("stats/", "tasks", "meta/episodes/")
    poorer = [name for name in table.schema.names if not name.startswith(gone)]
    pq.write_table(table.select(poorer), path)
    assert [episode.task for episode in Dataset.open(dataset).episodes] == tasks
    edits = {i: e for i, e in EDITS.items() if not e.deleted} | {2: EpisodeEdit(start=1)}
    saving.save(dataset, edits, tmp_path / "trimmed")
    assert_stats_fit(tmp_path / "trimmed")
    expected, everything = edited(dataset), states(dataset)
    saving.save(dataset, EDITS, tmp_path / "edited")
    assert_states(tmp_path / "edited", expected)
    split = ops.Split({"a": (0,), "b": (1, 2, 3)})
    saving.save(dataset, {}, tmp_path / "parts", operation=split)
    assert_states(tmp_path / "parts/b", everything[1:])
    # Also when it is the one that is added, and nothing is written to it.
    before = digest(dataset)
    saving.save(tmp_path / "parts/b", {}, tmp_path / "both", operation=ops.Merge((dataset,)))
    assert_states(tmp_path / "both", [*everything[1:], *everything])
    assert digest(dataset) == before


@needs_lerobot
def test_episodes_that_never_had_a_task(dataset: Path, tmp_path: Path) -> None:
    path = dataset / "meta/tasks.parquet"
    table = pq.read_table(path)
    names = ["" if name == demo.TASKS[1] else name for name in table.column("task").to_pylist()]
    at = table.schema.get_field_index("task")
    pq.write_table(table.set_column(at, table.schema.field(at), [names]), path)
    path = next(dataset.glob("meta/episodes/*/*.parquet"))
    table = pq.read_table(path)
    tasks = [
        [""] if task == [demo.TASKS[1]] else task for task in table.column("tasks").to_pylist()
    ]
    at = table.schema.get_field_index("tasks")
    pq.write_table(table.set_column(at, table.schema.field(at), [tasks]), path)
    saving.save(dataset, {0: EpisodeEdit(task="new")}, tmp_path / "named")
    assert [e.task for e in Dataset.open(tmp_path / "named").episodes] == [
        "new",
        "",
        demo.TASKS[0],
        "",
    ]


@needs_lerobot
def test_refusals(dataset: Path, second: Path, tmp_path: Path) -> None:
    other = Path(shutil.copytree(second, tmp_path / "other"))
    info = json.loads((other / "meta/info.json").read_text())
    (other / "meta/info.json").write_text(json.dumps({**info, "fps": 15}))
    refused: list[tuple[ops.Operation, Path | None, str]] = [
        (ops.Merge((other,)), tmp_path / "new", "15 fps, not 30"),
        (ops.Merge((second,)), None, "say where"),
        (ops.Merge((second,)), second / "inside", "inside"),
        (ops.RemoveFeatures(("index",)), None, "LeRobot needs it"),
        (ops.RemoveFeatures(("nothing",)), None, "no feature nothing"),
        (ops.ImagesToVideo(), tmp_path / "new", "stored as images"),
    ]
    before = digest(dataset)
    for operation, target, message in refused:
        with pytest.raises(saving.SaveError, match=message):
            saving.save(dataset, {}, target, operation=operation)
    with pytest.raises(saving.SaveError, match="val has no episodes left"):
        saving.save(
            dataset,
            {1: EpisodeEdit(deleted=True)},
            tmp_path / "new",
            operation=ops.Split({"train": (0,), "val": (1,)}),
        )
    assert digest(dataset) == before
    assert not list(tmp_path.glob(".*saving*"))


def variations() -> list[tuple[str, str, object]]:
    camera, codec = "observation.images.front", "h264"
    info = {"video.codec": codec, "video.pix_fmt": "yuv420p", "video.fps": 30}
    return [
        ("same", "action", {}),
        ("names", "action", {"names": ["a", "b", "c", "d", "e"]}),
        ("shape", "action", {"shape": [6]}),
        ("dtype", "action", {"dtype": "float64"}),
        ("codec", camera, {"info": {**info, "video.codec": "av1"}}),
        ("settings", camera, {"info": {**info, "video.crf": 50, "video.g": 9}}),
        ("depth", camera, {"info": {**info, "video.is_depth_map": True}}),
        ("depth-new", camera, {"info": {**info, "is_depth_map": True}}),
    ]


@needs_lerobot
@pytest.mark.parametrize(("name", "key", "change"), variations(), ids=[v[0] for v in variations()])
def test_datasets_fit_when_lerobot_says_so(
    dataset: Path, name: str, key: str, change: dict[str, Any]
) -> None:
    from lerobot.datasets.aggregate import features_equal_for_merge

    first = Dataset.open(dataset)
    camera = first.info["features"]["observation.images.front"]
    kept = ("video.codec", "video.pix_fmt", "video.fps")
    camera["info"] = {k: v for k, v in camera["info"].items() if k in kept}
    info = json.loads(json.dumps(first.info))
    info["features"][key].update(change)
    official = features_equal_for_merge(first.info["features"], info["features"])
    reason = ops.why_not_mergeable(first, info)
    assert (reason is None) == official, reason
    assert official == (name in ("same", "settings"))


@needs_lerobot
def test_merging_videos_with_other_settings(dataset: Path, tmp_path: Path) -> None:
    saving.save(dataset, {}, tmp_path / "small", operation=ops.Reencode(H264))
    merged = tmp_path / "merged"
    saving.save(dataset, {}, merged, operation=ops.Merge((tmp_path / "small",)))
    assert_states(merged, states(dataset) * 2)
    saving.save(dataset, {}, tmp_path / "av1", operation=ops.Reencode())
    with pytest.raises(saving.SaveError, match="front is av1, not h264: encode one again"):
        saving.save(dataset, {}, tmp_path / "no", operation=ops.Merge((tmp_path / "av1",)))


def test_no_space(dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backend, "is_available", lambda: True)
    usage = shutil.disk_usage(tmp_path)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=1000))
    with pytest.raises(saving.SaveError, match="not enough space"):
        saving.save(dataset, {}, tmp_path / "new")


@needs_lerobot
@pytest.mark.parametrize("step", ["merge", "split", "reencode", "remove_features"])
def test_a_failure_changes_nothing(
    dataset: Path, second: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("injected")

    monkeypatch.setattr(backend, step, fail)
    operation, target = {
        "merge": (ops.Merge((second,)), tmp_path / "new"),
        "split": (ops.Split({"a": (0,), "b": (2,)}), tmp_path / "new"),
        "reencode": (ops.Reencode(H264), None),
        "remove_features": (ops.RemoveFeatures(("action",)), None),
    }[step]
    before = digest(dataset)
    with pytest.raises(RuntimeError, match="injected"):
        saving.save(dataset, EDITS, target, operation=operation)
    assert digest(dataset) == before
    assert not (tmp_path / "new").exists() and not list(tmp_path.glob(".*saving*"))


@needs_lerobot
def test_cancelling(dataset: Path, tmp_path: Path) -> None:
    before = digest(dataset)
    slow = ops.Reencode(ops.Encoder(vcodec="libsvtav1", preset="0"), workers=2)
    task = saving.SaveTask(dataset, {}, None, tmp_path / "save.log", slow)
    seen: list[str] = []
    with pytest.raises(saving.Cancelled):
        for message in task.run():
            seen.append(str(message))
            if "Encoding" in str(message):
                threading.Timer(1.5, task.cancel).start()
    assert any("Encoding" in message for message in seen)
    assert digest(dataset) == before
    time.sleep(0.5)
    assert not list(dataset.parent.glob(".*saving*"))


@needs_lerobot
def test_it_is_too_late_to_cancel_once_the_result_is_put_in_place(
    dataset: Path, tmp_path: Path
) -> None:
    task = saving.SaveTask(dataset, EDITS, tmp_path / "new", tmp_path / "save.log")
    messages = list(task.run())
    assert isinstance(messages[-1], saving.SaveResult)
    assert not task.cancel()


@needs_lerobot
def test_roboloom_records_follow_their_episodes(
    dataset: Path, second: Path, tmp_path: Path
) -> None:
    other = Path(shutil.copytree(second, tmp_path / "other"))
    for root, lengths in ((dataset, LENGTHS), (other, (35, 45))):
        (root / "meta/roboloom.json").write_text(json.dumps({"robot": root.name}))
        (root / "meta/roboloom_config").mkdir()
        (root / f"meta/roboloom_config/{root.name}.json").write_text("{}")
        lines = [{"episode": i, "saved": root.name, "frames": n} for i, n in enumerate(lengths)]
        text = "".join(json.dumps(line) + "\n" for line in lines)
        (root / "meta/roboloom_episodes.jsonl").write_text(text)

    def records(root: Path) -> list[tuple[int, str, int, int]]:
        text = (root / "meta/roboloom_episodes.jsonl").read_text()
        rows = [json.loads(line) for line in text.splitlines()]
        return [(r["episode"], r["saved"], r["source_episode"], r["frames"]) for r in rows]

    merged = tmp_path / "merged"
    saving.save(dataset, EDITS, merged, operation=ops.Merge((second, other)))
    # The records skip the two episodes of the dataset that has none.
    assert records(merged) == [
        (0, "demo", 0, 25), (1, "demo", 2, 30), (2, "demo", 3, 40),
        (5, "other", 0, 35), (6, "other", 1, 45),
    ]  # fmt: skip
    assert len(list((merged / "meta/roboloom_config").iterdir())) == 2
    parts = tmp_path / "parts"
    saving.save(dataset, {}, parts, operation=ops.Split({"a": (3,), "b": (0, 1)}))
    assert records(parts / "a") == [(0, "demo", 3, 50)]
    assert records(parts / "b") == [(0, "demo", 0, 40), (1, "demo", 1, 60)]


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        ("train 0.8, val 0.2", {"train": tuple(range(8)), "val": (8, 9)}),
        ("train=80% val=10% test=10%", {"train": tuple(range(8)), "val": (8,), "test": (9,)}),
        ("a 0.5, b 0.1", {"a": tuple(range(5)), "b": tuple(range(5, 10))}),
        ("train 0-3 6, val 4-5", {"train": (0, 1, 2, 3, 6), "val": (4, 5)}),
        ("only: 9", {"only": (9,)}),
    ],
)
def test_reading_a_split(text: str, parts: dict[str, tuple[int, ...]]) -> None:
    assert ops.parse_split(text, range(10)).parts == parts


def test_a_split_counts_the_episodes_that_are_kept() -> None:
    kept = [0, 2, 3, 5]
    assert ops.parse_split("a 0.5 b 0.5", kept).parts == {"a": (0, 2), "b": (3, 5)}
    assert ops.parse_split("a 0-2 b 3-5", kept).parts == {"a": (0, 2), "b": (3, 5)}


@needs_lerobot
def test_shares_are_counted_as_lerobot_does() -> None:
    from lerobot.datasets.dataset_tools import _fractions_to_episode_indices as official

    for count in (3, 7, 10, 104):
        for shares in (
            {"a": 0.8, "b": 0.2},
            {"a": 0.98, "b": 0.01, "c": 0.01},
            {"a": 0.3, "b": 0.3},
        ):
            text = " ".join(f"{name} {share}" for name, share in shares.items())
            mine = ops.parse_split(text, range(count)).parts
            assert {n: list(p) for n, p in mine.items()} == official(count, shares)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "name at least one"),
        ("0.8", "start with a name"),
        ("a 0.8 b 0.3", "more than 1"),
        ("a 0.8 b 0-3", "every part"),
        ("a 0.8 b", "every part"),
        ("a 0-3 b 3-5", "episode 3 is in a and in b"),
        ("a 5-3", "backwards"),
        ("a 0-99", "no episode 10"),
        ("a 1/2", "cannot read"),
        ("a 1 a 2", "named twice"),
        ("a 0.0 b 1.0", "more than 0"),
    ],
)
def test_a_split_that_makes_no_sense(text: str, message: str) -> None:
    with pytest.raises(ops.OperationError, match=message):
        ops.parse_split(text, range(10))


def test_operations_survive_the_way_to_the_other_process() -> None:
    operations: list[ops.Operation] = [
        ops.Merge((Path("/a"), Path("/b"))),
        ops.Split({"train": (0, 1), "val": (2,)}),
        ops.RemoveFeatures(("action",)),
        ops.Reencode(ops.Encoder("h264", None, 5, "slow"), 3),
        ops.ImagesToVideo(),
        ops.RecomputeStats(True, 20, ("left",), 2),
        ops.RemoveUnusedFrames(),
    ]
    for operation in operations:
        assert ops.from_json(json.loads(json.dumps(ops.to_json(operation)))) == operation
