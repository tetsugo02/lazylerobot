"""Saving a dataset that is on another computer: it is done there, and safely."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import signal
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from conftest import make_original
from test_remote import far, place, stand_in  # noqa: F401
from textual.pilot import Pilot
from textual.widgets import SelectionList, Static

from lazylerobot import demo
from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import save as saving
from lazylerobot.edit.operations import Merge
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.edit.surroundings import Surroundings, look_around
from lazylerobot.edit.worker import Task
from lazylerobot.media.terminal import Terminal
from lazylerobot.remote.files import RemotePath
from lazylerobot.remote.place import OtherComputer, open_dataset
from lazylerobot.remote.ssh import Connection
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog, MessageDialog, TextDialog

needs_lerobot = pytest.mark.skipif(not backend.is_available(), reason="LeRobot is not installed")

EDITS = {0: EpisodeEdit(start=3, end=31), 1: EpisodeEdit(deleted=True), 2: EpisodeEdit(task="new")}


@pytest.fixture(scope="session")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One layout of the files is enough here."""
    return make_original(tmp_path_factory, per_file=3)


@pytest.fixture
def there(far: Path, original: Path, place: OtherComputer) -> RemotePath:  # noqa: F811
    shutil.copytree(original, far / "data" / "demo")
    root = open_dataset(RemotePath(place.home() / "data" / "demo", files=place.files)).root
    assert isinstance(root, RemotePath)
    return root


def contents(root: Path) -> dict[str, str]:
    """What is in the files. The order of the keys in JSON says nothing, and varies."""

    def content(path: Path) -> str:
        if path.suffix == ".json":
            return json.dumps(json.loads(path.read_text()), sort_keys=True)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    return {str(p.relative_to(root)): content(p) for p in root.rglob("*") if p.is_file()}


def until(condition: Callable[[], bool], seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.05)


def leftovers(folder: Path) -> list[Path]:
    return list(folder.glob(".*.saving-*"))


# --- asking


def test_what_the_other_computer_says_about_itself(there: RemotePath, far: Path) -> None:  # noqa: F811
    demo.create(far / "data" / "another", (4, 5))
    (far / ".profile").write_text("echo Welcome; echo '{}'; echo 3\n")  # shells like to talk
    said, here = look_around(there), Surroundings(far.resolve() / "data" / "demo")
    assert said.host == "robot-pc" and said.can_save == backend.is_available()
    for name in ("is_replaceable", "backups", "size", "video_sizes", "codecs"):
        assert getattr(said, name) == getattr(here, name)
    assert {str(path): info for path, info in said.nearby.items()} == {
        str(path): info for path, info in here.nearby.items()
    }
    assert said.unused_frames == 0
    assert said.path("~/data/demo") == there and said.path("data/demo") == there


@pytest.mark.parametrize(
    ("command", "message"),
    [
        ("sh -c 'exit 2'", "on robot-pc is too old. There, run\n\nuv tool upgrade lazylerobot"),
        ("sh -c 'exit 1'", "it stopped unexpectedly; see robot-pc:"),
        ("printf '{\"hello\": 0}\\n'", "On robot-pc, run\n\nuv tool upgrade"),
        ("printf '{\"hello\": 99}\\n'", "On this computer, run\n\nuv tool upgrade"),
    ],
)
def test_other_versions(there: RemotePath, far: Path, command: str, message: str) -> None:  # noqa: F811
    stand_in(far.parent / "bin" / "lazylerobot", command)
    with pytest.raises(saving.SaveError) as error:
        look_around(there)
    assert message in str(error.value)


def test_without_lazylerobot_there(far: Path, original: Path) -> None:  # noqa: F811
    shutil.copytree(original, far / "demo")
    connection = Connection("bare")
    try:
        dataset = OtherComputer(connection).open(far / "demo")
        assert len(dataset.episodes) == 4  # to look at it, nothing is needed there
        with pytest.raises(saving.SaveError, match="is needed on bare"):
            look_around(dataset.root)
    finally:
        connection.close()


# --- saving


@needs_lerobot
def test_it_saves_the_same_as_here(there: RemotePath, far: Path, tmp_path: Path) -> None:  # noqa: F811
    here = shutil.copytree(far / "data" / "demo", tmp_path / "demo")
    before = contents(here)
    *steps, result = saving.SaveTask(there, EDITS, None, tmp_path / "log").run()
    saving.save(here, EDITS)
    assert contents(far / "data" / "demo") == contents(here)
    assert isinstance(result, saving.SaveResult) and result.path == there
    assert isinstance(result.path, RemotePath) and isinstance(result.backup, RemotePath)
    assert contents(Path(str(result.backup))) == before
    assert any("Checking" in str(step) for step in steps)
    assert not leftovers(far / "data")
    assert "done" in (Path(os.environ["XDG_STATE_HOME"]) / "lazylerobot" / "save.log").read_text()


@pytest.fixture
def cut(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], None]]:
    """Cuts the connection right after something has been said to the other computer."""
    tell = Task._tell
    when: list[str] = []

    def told(orders: object, text: str) -> None:
        tell(orders, text)  # type: ignore[arg-type]
        if [text] == when:
            time.sleep(0.3)
            os.killpg(running[-1].pid, signal.SIGKILL)

    running: list[object] = []
    greet = Task._greet
    monkeypatch.setattr(Task, "_greet", lambda s, p, a: (running.append(p), greet(s, p, a))[1])
    monkeypatch.setattr(Task, "_tell", staticmethod(told))
    yield when.append


@needs_lerobot
@pytest.mark.parametrize("how", ["lost", "cancelled"])
def test_breaking_it_off(
    there: RemotePath,
    far: Path,  # noqa: F811
    tmp_path: Path,
    how: str,
) -> None:
    before = contents(far / "data" / "demo")
    task = saving.SaveTask(there, EDITS, None, tmp_path / "log")
    expected = saving.Cancelled if how == "cancelled" else saving.SaveError
    with pytest.raises(expected) as error:
        for step in task.run():
            assert leftovers(far / "data")
            if "Checking" in str(step):  # nearly everything is written
                process = task._task._process
                assert process is not None
                assert task.cancel() if how == "cancelled" else True
                os.killpg(process.pid, signal.SIGKILL) if how == "lost" else None
    assert not isinstance(error.value, saving.Unsure)
    until(lambda: not leftovers(far / "data"))
    assert contents(far / "data" / "demo") == before
    assert [p.name for p in (far / "data").iterdir()] == ["demo"]


@needs_lerobot
def test_losing_the_connection_when_it_was_told_to_go_on(
    there: RemotePath,
    far: Path,  # noqa: F811
    tmp_path: Path,
    cut: Callable[[str], None],
) -> None:
    slowly = (
        "import sys, time; from lazylerobot.cli import main; from lazylerobot.edit import save; "
        "swap = save._swap; save._swap = lambda *a: (time.sleep(1), swap(*a)); sys.exit(main())"
    )
    stand_in(far.parent / "bin" / "lazylerobot", f"\"{sys.executable}\" -c '{slowly}'")
    cut("go")
    before = contents(far / "data" / "demo")
    with pytest.raises(saving.Unsure, match="The connection to robot-pc was lost"):
        list(saving.SaveTask(there, EDITS, None, tmp_path / "log").run())
    until(lambda: (far / "data" / "_backup").exists() and (far / "data" / "demo").exists())
    until(lambda: not leftovers(far / "data"))
    assert len(Dataset.open(far / "data" / "demo").episodes) == 3
    (backup,) = (far / "data" / "_backup").iterdir()
    assert contents(backup) == before


@needs_lerobot
def test_an_operation_with_a_dataset_there(there: RemotePath, far: Path, tmp_path: Path) -> None:  # noqa: F811
    shutil.copytree(far / "data" / "demo", far / "data" / "other")
    operation, target = Merge((there.with_name("other"),)), there.with_segments("data/both")
    *_, result = saving.SaveTask(there, {}, target, tmp_path / "log", operation).run()
    assert isinstance(result, saving.SaveResult)
    assert str(result.path) == str(far.resolve() / "data" / "both") and result.episodes == 8


# --- on the screen


async def said(app: LazyLeRobot, kind: type, seconds: float = 60) -> str:
    async with asyncio.timeout(seconds):
        while not (isinstance(app.screen, kind) and app.screen.query(Static)):
            await asyncio.sleep(0.05)
    return str(app.screen.query(Static).first().content)


async def press(pilot: Pilot[None], *keys: str) -> None:
    for key in keys:
        await pilot.press(key)
        await pilot.pause()


@needs_lerobot
async def test_saving_with_the_keys(there: RemotePath, far: Path) -> None:  # noqa: F811
    address = f"robot-pc:{far.resolve()}/data"
    app = LazyLeRobot(open_dataset(there), Terminal("blocks"))
    async with app.run_test(size=(120, 40)) as pilot:
        await press(pilot, "d", "w")
        assert "Save as on robot-pc (1 deleted)" in await said(app, TextDialog)
        await press(pilot, "escape", "ctrl+s")
        text = await said(app, ConfirmDialog)
        assert f"Replace {address}/demo?" in text and f"{far.resolve()}/data/_backup" in text
        await press(pilot, "y")
        text = await said(app, MessageDialog)
        assert f"Saved {address}/demo" in text and "3 episodes" in text
        assert isinstance(app.dataset.root, RemotePath) and len(app.dataset.episodes) == 3
        assert not app.session.dirty
        await press(pilot, "escape", "m")
        app.screen.dismiss("info")
        text = await said(app, MessageDialog)
        assert f"{address}/demo" in text and "MB" in text
        await press(pilot, "escape", "m")
        app.screen.dismiss("merge")
        async with asyncio.timeout(20):
            while not app.screen.query(SelectionList):
                await asyncio.sleep(0.05)


async def test_what_is_missing_there_is_said(there: RemotePath, far: Path) -> None:  # noqa: F811
    stand_in(far.parent / "bin" / "lazylerobot", "sh -c 'exit 127'")
    app = LazyLeRobot(open_dataset(there), Terminal("blocks"))
    async with app.run_test(size=(120, 40)) as pilot:
        await press(pilot, "d", "ctrl+s")
        text = await said(app, MessageDialog)
        assert "lazylerobot is needed on robot-pc" in text and "uv tool install" in text
        await press(pilot, "escape")
        assert app.session.get(0).deleted
