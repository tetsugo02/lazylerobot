"""Saving, checked by loading the result with LeRobot. Skipped without LeRobot."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import save as saving
from lazylerobot.edit.session import EpisodeEdit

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


@pytest.mark.parametrize("step", ["trim_dataset", "_verify", "_swap"])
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

    def shifted(root: Path, ranges: dict[int, tuple[int, int]], *functions: Any) -> None:
        import pyarrow.parquet as pq

        trim(root, ranges, *functions)
        path = next(root.glob("meta/episodes/*/*.parquet"))
        table = pq.read_table(path)
        column = "videos/observation.images.front/from_timestamp"
        moved = table.column(column).to_pylist()
        moved[1] += 1 / 30
        index = table.schema.get_field_index(column)
        pq.write_table(table.set_column(index, column, [moved]), path)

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
    messages = list(
        saving.run_in_subprocess(dataset, ALL, tmp_path / "edited", tmp_path / "save.log")
    )
    assert isinstance(messages[-1], saving.SaveResult)
    assert messages[-1].episodes == 3
    assert "Checking the result against the original" in messages
    with pytest.raises(saving.SaveError, match="already exists"):
        list(saving.run_in_subprocess(dataset, ALL, tmp_path / "edited", tmp_path / "save.log"))
