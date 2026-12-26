"""Datasets of the LeRobot team, as they are on the Hugging Face Hub.

They have features and quirks that the synthetic ones lack. This needs a connection, so it
only runs when LAZYLEROBOT_ONLINE is set.
"""

from __future__ import annotations

import os
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit import save as saving
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.media.decoder import ImageSource, VideoSource
from lazylerobot.remote.hub import Hub
from lazylerobot.remote.place import open_dataset

pytestmark = pytest.mark.skipif(
    not (os.environ.get("LAZYLEROBOT_ONLINE") and backend.is_available()),
    reason="downloads datasets; set LAZYLEROBOT_ONLINE to run it",
)

NAMES = ("pusht", "pusht_image", "tokyo_u_lsmo")
"""Video, images, and a real robot; with booleans, and many episodes to a file."""


@pytest.fixture(params=NAMES)
def official(request: pytest.FixtureRequest) -> Path:
    from huggingface_hub import snapshot_download

    return Path(snapshot_download(f"lerobot/{request.param}", repo_type="dataset", token=False))


def states(root: Path) -> list[np.ndarray[tuple[int, ...], np.dtype[np.float64]]]:
    dataset = Dataset.open(root)
    key = "observation.state"
    return [dataset.read_columns(e, [key])[key] for e in dataset.episodes]


def test_the_pictures_are_those_that_lerobot_reads(official: Path) -> None:
    dataset = Dataset.open(official)
    frames = backend.open_dataset(official)
    camera = dataset.cameras[0]
    height, width, _ = dataset.features[camera].shape
    first = np.cumsum([0, *(e.length for e in dataset.episodes)])
    for index in (0, 7, len(dataset.episodes) - 1):
        episode = dataset.episodes[index]
        source = (
            VideoSource(episode.videos[camera], dataset.fps)
            if camera in episode.videos
            else ImageSource(dataset, episode, camera)
        )
        for frame in (0, episode.length // 2, episode.length - 1):
            shown = source.read(frame, (width, height)) / 255
            expected = backend.read_frame(frames, int(first[index]) + frame)[camera]
            np.testing.assert_allclose(shown, expected.transpose(1, 2, 0), atol=1.5 / 255)


def test_reading_it_straight_from_the_hub(official: Path) -> None:
    here, name = Dataset.open(official), official.parent.parent.name.rpartition("--")[2]
    with closing(Hub(f"lerobot/{name}")) as hub:
        there = open_dataset(hub.root)
        # LeRobot takes the version that has a tag. It need not be the newest one.
        assert there.features == here.features and there.stats == here.stats
        assert [(e.length, e.task) for e in there.episodes] == [
            (e.length, e.task) for e in here.episodes
        ]
        camera, key = here.cameras[0], "observation.state"
        for index in (0, len(here.episodes) - 1):
            pictures, values = [], []
            for dataset in (here, there):
                episode = dataset.episodes[index]
                source = (
                    VideoSource(episode.videos[camera], dataset.fps)
                    if camera in episode.videos
                    else ImageSource(dataset, episode, camera)
                )
                pictures.append(source.read(episode.length // 2, (96, 96)))
                values.append(dataset.read_columns(episode, [key])[key])
            np.testing.assert_array_equal(*pictures)
            np.testing.assert_array_equal(*values)


def test_saving_it_from_the_hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The Hub sends large files in a way of its own, which the stand-in for it does not know."""
    from huggingface_hub import snapshot_download

    monkeypatch.setenv("HF_LEROBOT_HOME", str(tmp_path / "lerobot"))
    with closing(Hub("lerobot/pusht")) as hub:
        first = {0: EpisodeEdit(deleted=True)}
        task = saving.SaveTask(hub.root, first, tmp_path / "saved", tmp_path / "log")
        *steps, result = task.run()
    assert isinstance(result, saving.SaveResult) and result.episodes == 205
    assert any(str(step).startswith("Downloading: ") for step in steps)
    whole = Path(snapshot_download("lerobot/pusht", repo_type="dataset", token=False))
    for one, other in zip(states(tmp_path / "saved"), states(whole)[1:], strict=True):
        np.testing.assert_array_equal(one, other)


def test_editing(official: Path, tmp_path: Path) -> None:
    old = states(official)
    edits = {
        0: EpisodeEdit(deleted=True),
        1: EpisodeEdit(start=3, end=len(old[1]) - 2),
        2: EpisodeEdit(task="a new task"),
    }
    saving.save(official, edits, tmp_path / "edited")
    new = states(tmp_path / "edited")
    expected = [old[1][3:-2], *old[2:]]
    assert len(new) == len(expected)
    for one, other in zip(new, expected, strict=True):
        np.testing.assert_array_equal(one, other)
    assert Dataset.open(tmp_path / "edited").episodes[1].task == "a new task"


def test_splitting_and_merging_back(official: Path, tmp_path: Path) -> None:
    old = states(official)
    parts = ops.parse_split("train 0.8, val 0.2", range(len(old)))
    saving.save(official, {}, tmp_path / "parts", operation=parts)
    merge = ops.Merge((tmp_path / "parts/val",))
    saving.save(tmp_path / "parts/train", {}, tmp_path / "back", operation=merge)
    for one, other in zip(states(tmp_path / "back"), old, strict=True):
        np.testing.assert_array_equal(one, other)


def test_images_to_video(tmp_path: Path) -> None:
    from huggingface_hub import snapshot_download

    root = Path(snapshot_download("lerobot/pusht_image", repo_type="dataset", token=False))
    first = {i: EpisodeEdit(deleted=True) for i in range(20, 206)}  # enough, and quicker
    saving.save(root, first, tmp_path / "video", operation=ops.ImagesToVideo())
    saving.save(tmp_path / "video", {0: EpisodeEdit(deleted=True)}, tmp_path / "less")
    for one, other in zip(states(tmp_path / "less"), states(root)[1:20], strict=True):
        np.testing.assert_array_equal(one, other)
