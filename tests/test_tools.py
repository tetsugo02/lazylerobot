"""The menu of tools, driven by keys, without a terminal."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from test_app import original, running, until  # noqa: F401
from textual.pilot import Pilot
from textual.widgets import Button, Checkbox, Input, OptionList, SelectionList, Static

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import operations as ops
from lazylerobot.edit import upload as uploading
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.edit.surroundings import CODECS, Surroundings, available_codecs
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog, MessageDialog, ProgressDialog
from lazylerobot.tui.tools import (
    MergeDialog,
    RemoveFeaturesDialog,
    SplitDialog,
    StatsDialog,
    UnusedFramesDialog,
    UploadDialog,
    describe,
    tools_for,
)

needs_lerobot = pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")


@pytest.fixture
def lerobot_or_not(monkeypatch: pytest.MonkeyPatch) -> None:
    """The dialogs themselves work without LeRobot."""
    monkeypatch.setattr(backend, "is_available", lambda: True)


async def choose(app: LazyLeRobot, pilot: Pilot[None], tool: str, dialog: type) -> None:
    await pilot.press("m")
    await until(lambda: bool(app.screen.query(OptionList)))
    menu = app.screen.query_one(OptionList)
    menu.highlighted = menu.get_option_index(tool)
    await pilot.press("enter")
    await until(lambda: isinstance(app.screen, dialog))
    await pilot.pause()


def outcome(app: LazyLeRobot) -> str:
    return str(app.screen.query_one("#outcome", Static).render())


async def says(app: LazyLeRobot, *parts: str, seconds: float = 60) -> None:
    """Wait until the dialog on top says all of this."""
    await until(lambda: all(part in message(app) for part in parts), seconds)


def message(app: LazyLeRobot) -> str:
    return "".join(str(shown.render()) for shown in app.screen.query(Static))


@needs_lerobot
async def test_merging_and_the_marks_of_the_original(dataset: Path, tmp_path: Path) -> None:
    second = Path(shutil.copytree(dataset, tmp_path / "second"))
    slower = Path(shutil.copytree(dataset, tmp_path / "slower"))
    info = json.loads((slower / "meta/info.json").read_text())
    (slower / "meta/info.json").write_text(json.dumps({**info, "fps": 15}))
    async with running(dataset) as (app, pilot):
        await pilot.press("d")
        await choose(app, pilot, "merge", MergeDialog)
        listed = app.screen.query_one(SelectionList)
        assert [listed.get_option_at_index(i).disabled for i in range(2)] == [False, True]
        assert "15 fps, not 30" in str(listed.get_option_at_index(1).prompt)
        assert "at least one other" in outcome(app)
        assert app.screen.query_one("#start", Button).disabled
        listed.focus()
        await pilot.press("space")
        await pilot.pause()
        assert "7 episodes" in outcome(app) and "marks are applied first" in outcome(app)
        await pilot.click("#start")
        await says(app, "demo_merged", "checked")
        assert app.dataset.root == tmp_path / "demo_merged"
        assert len(app.dataset.episodes) == 7 and not app.session.dirty
    assert len(Dataset.open(second).episodes) == 4
    async with running(dataset) as (app, _):  # it was not replaced, so its marks are kept
        assert app.session.get(0).deleted


@needs_lerobot
async def test_splitting(dataset: Path, tmp_path: Path) -> None:
    async with running(dataset) as (app, pilot):
        await choose(app, pilot, "split", SplitDialog)
        assert "train: 3 episodes" in outcome(app) and "(0-2)" in outcome(app)
        field = app.screen.query_one("#parts", Input)
        field.value = "a 0-1, b 1"
        await pilot.pause()
        assert "episode 1 is in a and in b" in outcome(app)
        field.value = "a 0 2, b 3"
        await pilot.pause()
        assert "in no part: 1" in outcome(app)
        field.focus()
        await pilot.press("enter")
        await says(app, "a: 2 episodes", "unchanged")
        assert app.dataset.root == dataset  # it stays open
    assert len(Dataset.open(tmp_path / "demo_split/a").episodes) == 2


@needs_lerobot
async def test_removing_features_in_place(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("shift+right", "i")
        await choose(app, pilot, "remove", RemoveFeaturesDialog)
        listed = app.screen.query_one(SelectionList)
        listed.select("observation.images.wrist")
        app.screen.query_one("#replace", Checkbox).value = True
        await pilot.pause()
        assert app.screen.query_one("#target", Input).disabled
        await pilot.click("#start")
        await says(app, "_backup")
        assert app.dataset.cameras == ["observation.images.front"]
        assert app.dataset.episodes[0].length == 30 and not app.session.dirty


@needs_lerobot
async def test_cancelling_from_the_screen(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        operation = ops.Reencode(ops.Encoder("libsvtav1", preset="0"))
        app._save(None, operation)
        await says(app, "Encoding")
        assert isinstance(app.screen, ProgressDialog)
        await pilot.press("escape")
        await until(lambda: not isinstance(app.screen, ProgressDialog))
        assert len(app.dataset.episodes) == 4
    assert not list(dataset.parent.glob(".*saving*")) and not (dataset.parent / "_backup").exists()


@pytest.mark.usefixtures("lerobot_or_not")
async def test_what_the_other_dialogs_ask_for(
    dataset: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[Path | None, ops.Operation | None]] = []
    monkeypatch.setattr(LazyLeRobot, "_save", lambda _, *order: asked.append(order))
    async with running(dataset) as (app, pilot):
        await choose(app, pilot, "stats", StatsDialog)
        app.screen.query_one("#relative", Checkbox).value = True
        app.screen.query_one("#chunk", Input).value = "none"
        await pilot.pause()
        assert "whole number" in outcome(app)
        app.screen.query_one("#chunk", Input).value = "16"
        app.screen.query_one("#exclude", Input).value = "left, right"
        app.screen.query_one("#replace", Checkbox).value = True
        await pilot.pause()
        await pilot.click("#start")
        await until(lambda: len(asked) == 1)
        assert asked[0] == (None, ops.RecomputeStats(True, 16, ("left", "right")))

        from lazylerobot.tui.tools import ReencodeDialog

        await choose(app, pilot, "reencode", ReencodeDialog)
        app.screen.query_one("#crf", Input).value = "23"
        app.screen.query_one("#interval", Input).value = "60"
        await pilot.pause()
        assert "random access" in outcome(app)
        app.screen.query_one("#target", Input).value = str(dataset)
        await pilot.pause()
        assert "already exists" in outcome(app)
        await pilot.press("escape")
        await pilot.pause()
        assert len(asked) == 1


@pytest.mark.usefixtures("lerobot_or_not")
async def test_nothing_to_remove(dataset: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async with running(dataset) as (app, pilot):
        await choose(app, pilot, "unused", UnusedFramesDialog)
        assert "there are none" in outcome(app)
        await pilot.press("escape")
        monkeypatch.setattr("lazylerobot.edit.trim.unused_frames", lambda _: 34)
        await choose(app, pilot, "unused", UnusedFramesDialog)
        assert "Removes 34 frames" in outcome(app)


def test_which_tools_fit(dataset: Path) -> None:
    opened = Dataset.open(dataset)
    reasons = {tool.key: tool.why_not for tool in tools_for(opened)}
    assert reasons["convert"] == "no images"
    assert not any(reason for key, reason in reasons.items() if key != "convert")
    text = describe(opened, Surroundings(opened.root))
    for part in ("180 at 30 fps, 6s", "observation.images.front", "h264", "pick up the cube"):
        assert part in text


@needs_lerobot
def test_the_codecs_are_known_to_lerobot() -> None:
    from lerobot.configs.video import VALID_VIDEO_CODECS

    assert set(CODECS) <= VALID_VIDEO_CODECS
    assert {"libsvtav1", "h264"} <= available_codecs().keys()
    assert ops.Encoder().options()["vcodec"] == "libsvtav1"


async def test_changing_many_tasks_is_one_step(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("down", "d", "up")  # episodes 0 and 2 share a task, so do 1 and 3
        await pilot.press("T")
        await until(lambda: bool(app.screen.query(Input)))
        app.screen.query_one(Input).value = "grab the cube"
        await pilot.press("enter")
        await until(lambda: len(app.session.edits) == 3)
        assert {i: e.task for i, e in app.session.edits.items()} == {
            0: "grab the cube",
            1: None,
            2: "grab the cube",
        }
        await pilot.press("u")
        assert app.session.edits == {1: EpisodeEdit(deleted=True)}


# --- uploading: nothing here talks to the Hugging Face Hub


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    state: dict[str, Any] = {"account": "someone", "found": None, "sent": []}

    class FakeTask:
        def __init__(self, root: Path, upload: uploading.Upload, log: Path) -> None:
            state["sent"].append((root, upload))

        def run(self) -> Iterator[str]:
            yield "Uploading"

        def cancel(self) -> bool:
            return True

    monkeypatch.setattr(backend, "is_available", lambda: True)
    monkeypatch.setattr(backend, "hub_account", lambda: state["account"])
    monkeypatch.setattr(backend, "hub_visibility", lambda _: state["found"])
    monkeypatch.setattr("lazylerobot.tui.app.UploadTask", FakeTask)
    yield state


async def test_uploading_is_private_and_asks_first(dataset: Path, hub: dict[str, Any]) -> None:
    async with running(dataset) as (app, pilot):
        await choose(app, pilot, "upload", UploadDialog)
        assert app.screen.query_one("#repo", Input).value == "someone/demo"
        await pilot.click("#continue")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        await says(app, "datasets/someone/demo", "private", "apache-2.0")
        await pilot.press("n")
        await pilot.pause()
        assert not hub["sent"]

        hub["found"] = "PUBLIC"
        await choose(app, pilot, "upload", UploadDialog)
        await pilot.click("#continue")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        await says(app, "exists already and is PUBLIC")
        await pilot.press("y")
        await until(lambda: isinstance(app.screen, MessageDialog))
        assert hub["sent"] == [(dataset, uploading.Upload("someone/demo", private=True))]


async def test_uploading_warns_of_trimmed_frames(
    dataset: Path, hub: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("lazylerobot.edit.trim.unused_frames", lambda _: 34)
    async with running(dataset) as (app, pilot):
        await choose(app, pilot, "upload", UploadDialog)
        await pilot.click("#continue")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        await says(app, "34 frames that belong to no episode", "Remove trimmed frames")


async def test_uploading_needs_a_login_and_no_marks(dataset: Path, hub: dict[str, Any]) -> None:
    async with running(dataset) as (app, pilot):
        hub["account"] = None
        await choose(app, pilot, "upload", MessageDialog)
        await says(app, "hf auth login")
        await pilot.press("escape", "d")
        await choose(app, pilot, "upload", MessageDialog)
        await says(app, "unsaved marks")


@needs_lerobot
def test_only_the_dataset_itself_is_uploaded(
    dataset: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from huggingface_hub.utils import filter_repo_objects
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(LeRobotDataset, "push_to_hub", lambda _, **k: calls.append(k))
    request = {"root": str(dataset), "repo_id": "me/x", "private": True, "license": None}
    uploading.perform(request, lambda _: None, lambda: None)
    assert (calls[0]["private"], calls[0]["license"]) == (True, None)
    (dataset / "secret.env").write_text("no")
    files = [str(p.relative_to(dataset)) for p in dataset.rglob("*") if p.is_file()]
    sent = set(filter_repo_objects(files, allow_patterns=calls[0]["allow_patterns"]))
    assert set(files) - sent == {"secret.env"}
