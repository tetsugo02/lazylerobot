"""Saving, checked by loading the result with LeRobot. Skipped without LeRobot."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit import save as saving
from lazylerobot.edit import trim
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.media import cut

pytestmark = pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")

ALL = {
    0: EpisodeEdit(start=5, end=30),
    1: EpisodeEdit(deleted=True),
    2: EpisodeEdit(task="a new task"),
    3: EpisodeEdit(start=10, task="stack the cubes"),
}


def digest(root: Path) -> dict[str, str]:
    files = [p for p in sorted(root.rglob("*")) if p.is_file()]
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


@pytest.mark.parametrize(
    "edits",
    [
        {1: EpisodeEdit(start=7, end=50)},
        {0: EpisodeEdit(deleted=True), 2: EpisodeEdit(deleted=True)},
        {2: EpisodeEdit(task="a new task")},
        ALL,
    ],
    ids=["trim", "delete", "task", "all"],
)
def test_every_kept_frame_survives(
    dataset: Path, tmp_path: Path, edits: dict[int, EpisodeEdit]
) -> None:
    before = digest(dataset)
    target = tmp_path / "edited"
    result = saving.save(dataset, edits, target)
    assert digest(dataset) == before
    assert result.backup is None

    old, new = Dataset.open(dataset), Dataset.open(target)
    kept = saving.plan(old, edits)
    loaded = backend.open_dataset(target)
    assert len(loaded) == new.total_frames == result.frames == new.info["total_frames"]
    states, position = [], 0
    for episode in kept:
        source, copy = old.episodes[episode.source], new.episodes[episode.index]
        assert copy.task == (episode.task or source.task)
        for key in ("observation.state", "action"):
            expected = old.read_columns(source, [key])[key][episode.start : episode.end]
            actual = new.read_columns(copy, [key])[key]
            np.testing.assert_array_equal(actual, expected)
        states.append(new.read_columns(copy, ["observation.state"])["observation.state"])
        numbering = new.read_columns(copy, ["index", "timestamp"])
        np.testing.assert_array_equal(numbering["index"][:, 0], position + np.arange(copy.length))
        np.testing.assert_allclose(
            numbering["timestamp"][:, 0], np.arange(copy.length) / 30, atol=1e-5
        )
        position += copy.length
    stats, joined = new.stats["observation.state"], np.concatenate(states)
    np.testing.assert_allclose(stats["min"], joined.min(0), atol=1e-5)
    np.testing.assert_allclose(stats["max"], joined.max(0), atol=1e-5)
    np.testing.assert_allclose(stats["mean"], joined.mean(0), atol=1e-5)
    assert stats["count"] == [new.total_frames]


def frames_in_videos(root: Path) -> dict[str, int]:
    """For each camera, how many frames can be got out of its files."""
    return {
        folder.name: sum(
            sum(1 for _ in container.decode(video=0))
            for path in folder.rglob("*.mp4")
            for container in [av.open(str(path))]
        )
        for folder in (root / "videos").iterdir()
    }


CUTS = {
    "start": {1: EpisodeEdit(start=7)},
    "end": {1: EpisodeEdit(end=44)},
    "all": ALL,
    "every": {i: EpisodeEdit(start=i + 3, end=i + 21) for i in range(4)},
    "two-frames": {2: EpisodeEdit(start=13, end=15)},
}


@pytest.mark.parametrize("edits", CUTS.values(), ids=CUTS.keys())
def test_trimmed_frames_are_not_in_the_videos(
    dataset: Path, tmp_path: Path, edits: dict[int, EpisodeEdit]
) -> None:
    result = saving.save(dataset, edits, tmp_path / "edited")
    frames = frames_in_videos(tmp_path / "edited")
    assert len(frames) == 2 and set(frames.values()) == {result.frames}
    assert result.unused_frames == 0


@pytest.fixture
def trimmed_before(dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """As lazylerobot 0.2.1 saved it: the frames are only hidden."""
    with monkeypatch.context() as patched:
        patched.setattr(saving, "unused_frames", lambda _: 0)
        patched.setattr("lazylerobot.edit.verify.unused_frames", lambda _: 0)
        saving.save(dataset, {1: EpisodeEdit(start=7, end=50)}, tmp_path / "before")
    assert trim.unused_frames(Dataset.open(tmp_path / "before")) == 2 * 17
    return tmp_path / "before"


@pytest.mark.parametrize("operation", [None, ops.RemoveUnusedFrames(), ops.RecomputeStats()])
def test_frames_that_were_trimmed_before_go_too(
    trimmed_before: Path, operation: ops.Operation | None
) -> None:
    edits = {} if operation else {3: EpisodeEdit(task="other")}
    before = digest(trimmed_before)
    result = saving.save(trimmed_before, edits, operation=operation)
    assert set(frames_in_videos(result.path).values()) == {180 - 17}
    assert result.backup is not None and digest(result.backup) == before


def test_merging_and_splitting_drop_them_too(trimmed_before: Path, tmp_path: Path) -> None:
    merge = ops.Merge((trimmed_before,))
    saving.save(tmp_path / "demo", {}, tmp_path / "merged", operation=merge)
    assert set(frames_in_videos(tmp_path / "merged").values()) == {180 + 163}
    split = ops.Split({"a": (0, 1), "b": (2, 3)})
    saving.save(trimmed_before, {}, tmp_path / "parts", operation=split)
    assert set(frames_in_videos(tmp_path / "parts/a").values()) == {40 + 43}


def test_a_check_that_no_trimmed_frame_is_left(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(saving, "remove_unused_frames", lambda *_: 0)
    with pytest.raises(saving.SaveError, match="belong to no episode"):
        saving.save(dataset, {1: EpisodeEdit(start=7)}, tmp_path / "edited")


def test_videos_that_cannot_be_cut_are_reported(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> int:
        raise cut.CannotCut("injected")

    monkeypatch.setattr(cut, "keep_frames", refuse)
    result = saving.save(dataset, {1: EpisodeEdit(start=7)}, tmp_path / "edited")
    assert result.unused_frames == 2 * 7
    assert not list(tmp_path.rglob("*.cutting.mp4"))


def test_the_check_notices_a_wrong_copy(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first frame is encoded again and may differ a little. Those behind it may not."""
    keep = cut.keep_frames

    def worse(path: Path, target: Path, ranges: list[cut.Range], fps: float, encoder: Any) -> int:
        (begin, end), *others = ranges
        if begin:  # the trimmed episode: one frame later than asked for
            ranges = [(begin + 1, end + 1), *others]
        return keep(path, target, ranges, fps, encoder)

    monkeypatch.setattr(cut, "keep_frames", worse)
    with pytest.raises(saving.SaveError, match="check failed"):
        saving.save(dataset, {0: EpisodeEdit(start=7, end=30)}, tmp_path / "edited")


def test_lerobot_goes_on_with_a_trimmed_dataset(dataset: Path, tmp_path: Path) -> None:
    """It deletes, loads a part, and records more, as with a dataset of its own."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    root = tmp_path / "edited"
    saving.save(dataset, {i: EpisodeEdit(start=3, end=25) for i in (0, 1, 3)}, root)
    assert len(LeRobotDataset("edited", root=root, episodes=[1, 3])) == 44
    backend.delete_episodes(root, tmp_path / "fewer", [1])
    assert set(frames_in_videos(tmp_path / "fewer").values()) == {22 + 30 + 22}

    more = LeRobotDataset.resume("edited", root=root)
    for frame in range(12):
        values: dict[str, Any] = {}
        for key, feature in more.meta.features.items():
            if feature["dtype"] == "video":
                values[key] = np.full(feature["shape"], 20 * frame, np.uint8)
            elif key in ("observation.state", "action"):
                values[key] = np.full(5, frame, np.float32)
            elif key == "next.done":
                values[key] = np.array([frame == 11])
        more.add_frame({**values, "task": "more"})
    more.save_episode()
    more.finalize()
    longer = Dataset.open(root)
    assert [e.length for e in longer.episodes] == [22, 22, 30, 22, 12]
    assert set(frames_in_videos(root).values()) == {108}
    saving.save(root, {4: EpisodeEdit(start=5)}, tmp_path / "again")
    assert set(frames_in_videos(tmp_path / "again").values()) == {103}


def test_a_saved_dataset_can_be_edited_again(dataset: Path, tmp_path: Path) -> None:
    once, twice = tmp_path / "once", tmp_path / "twice"
    saving.save(dataset, ALL, once)
    saving.save(once, {0: EpisodeEdit(start=5, end=20), 1: EpisodeEdit(deleted=True)}, twice)
    old, new = Dataset.open(dataset), Dataset.open(twice)
    expected = old.read_columns(old.episodes[0], ["action"])["action"][10:25]
    np.testing.assert_array_equal(new.read_columns(new.episodes[0], ["action"])["action"], expected)


def test_replacing_keeps_a_backup(dataset: Path) -> None:
    before = digest(dataset)
    result = saving.save(dataset, ALL)
    assert result.path == dataset
    assert result.backup is not None and digest(result.backup) == before
    assert [e.length for e in Dataset.open(dataset).episodes] == [25, 30, 40]


@pytest.mark.parametrize("step", ["trim_dataset", "verify", "_swap"])
def test_a_failure_changes_nothing(
    dataset: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("injected")

    before = digest(dataset)
    monkeypatch.setattr(saving, step, fail)
    with pytest.raises(RuntimeError, match="injected"):
        saving.save(dataset, ALL)
    assert digest(dataset) == before
    assert not list(dataset.parent.glob(".demo.saving-*"))


def test_the_original_returns_when_the_last_rename_fails(
    dataset: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = digest(dataset)
    rename = Path.rename

    def broken(self: Path, target: Path) -> Path:
        if ".saving-" in str(self):
            raise OSError("injected")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", broken)
    with pytest.raises(OSError, match="injected"):
        saving.save(dataset, ALL)
    assert digest(dataset) == before


def test_the_check_notices_a_video_off_by_one_frame(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    trim = saving.trim_dataset

    def shifted(root: Path, ranges: dict[int, tuple[int, int]], *functions: Any) -> bool:
        import pyarrow.parquet as pq

        trim(root, ranges, *functions)
        path = next(root.glob("meta/episodes/*/*.parquet"))
        table = pq.read_table(path)
        column = "videos/observation.images.front/from_timestamp"
        moved = table.column(column).to_pylist()
        moved[1] += 1 / 30
        index = table.schema.get_field_index(column)
        pq.write_table(table.set_column(index, column, [moved]), path)
        return True

    monkeypatch.setattr(saving, "trim_dataset", shifted)
    with pytest.raises(saving.SaveError, match="check failed"):
        saving.save(dataset, {1: EpisodeEdit(start=3, end=40)}, tmp_path / "edited")
    assert not (tmp_path / "edited").exists()


def test_refusals(dataset: Path) -> None:
    with pytest.raises(saving.SaveError, match="already exists"):
        saving.save(dataset, {}, dataset)
    with pytest.raises(saving.SaveError, match="every episode"):
        saving.save(dataset, {i: EpisodeEdit(deleted=True) for i in range(4)})


def test_roboloom_records_follow_their_episodes(dataset: Path, tmp_path: Path) -> None:
    (dataset / "meta/roboloom.json").write_text('{"robot": "demo"}')
    lines = [
        {"episode": i, "saved": "now", "task": "t", "frames": n}
        for i, n in enumerate((40, 60, 30, 50))
    ]
    lines += [{"episode": 3, "label": "success"}, {"episode": 1, "label": "failure"}]
    records = dataset / "meta/roboloom_episodes.jsonl"
    records.write_text("".join(json.dumps(line) + "\n" for line in lines))
    (dataset / "notes.txt").write_text("mine")
    result = saving.save(dataset, ALL, tmp_path / "edited")
    text = (tmp_path / "edited/meta/roboloom_episodes.jsonl").read_text()
    written = [json.loads(line) for line in text.splitlines()]
    assert [(w["episode"], w.get("source_episode"), w.get("frames")) for w in written] == [
        (0, 0, 25), (1, 2, 30), (2, 3, 40), (2, None, None),
    ]  # fmt: skip
    assert written[-1]["label"] == "success"
    assert result.not_carried_over == ["notes.txt"]


def test_in_a_subprocess(dataset: Path, tmp_path: Path) -> None:
    log = tmp_path / "save.log"
    messages = list(saving.SaveTask(dataset, ALL, tmp_path / "edited", log).run())
    assert isinstance(messages[-1], saving.SaveResult)
    assert messages[-1].episodes == 3
    assert "Checking the result against the original" in messages
    with pytest.raises(saving.SaveError, match="already exists"):
        list(saving.SaveTask(dataset, ALL, tmp_path / "edited", log).run())
