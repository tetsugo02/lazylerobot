"""Datasets on the Hugging Face Hub: they are read while one looks at them, and saved here."""

from __future__ import annotations

import asyncio
import shutil
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import make_original
from far_hub import FarHub, commit_of
from huggingface_hub.errors import HTTPError
from textual.app import App
from textual.pilot import Pilot
from textual.widgets import Input, OptionList, Static

from lazylerobot import cli, demo
from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import save as saving
from lazylerobot.edit.operations import Split
from lazylerobot.edit.session import EditSession, EpisodeEdit
from lazylerobot.edit.surroundings import Surroundings, look_around
from lazylerobot.media.decoder import Decoder, FrameRequest, FrameSet, VideoSource
from lazylerobot.media.terminal import Terminal
from lazylerobot.remote.files import RemotePath, told
from lazylerobot.remote.hub import Hub, copy_here
from lazylerobot.remote.place import open_dataset
from lazylerobot.remote.sftp import ConnectionLost
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog, MessageDialog, ProgressDialog, TextDialog
from lazylerobot.tui.tools import DIALOGS, OperationDialog, ToolMenu, tools_for

needs_lerobot = pytest.mark.skipif(not backend.is_available(), reason="LeRobot is not installed")

NAME = "somebody/demo"


@pytest.fixture(scope="session")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One layout of the files is enough here."""
    return make_original(tmp_path_factory, per_file=3)


@pytest.fixture
def there(hub: FarHub, original: Path) -> Iterator[Dataset]:
    """A dataset on the Hub, open."""
    hub.add(NAME, original)
    with closing(Hub(NAME)) as source:
        yield open_dataset(source.root)


def show(dataset: Dataset, episodes: list[int], stay: float = 0) -> list[FrameSet]:
    """What the screen does: ask for the first frame of one episode after the other."""
    delivered: list[FrameSet] = []
    arrived = threading.Event()

    def deliver(frames: FrameSet) -> None:
        delivered.append(frames)
        arrived.set()

    decoder = Decoder(dataset, deliver)
    sizes = dict.fromkeys(dataset.cameras, (64, 48))
    for episode in episodes:
        arrived.clear()
        decoder.request(FrameRequest(episode, 0, sizes, sizes))
        assert arrived.wait(10)
        time.sleep(stay)
    decoder.stop()
    decoder._thread.join(10)
    return delivered


# --- reading


def test_a_dataset_is_read_as_if_it_were_here(there: Dataset, original: Path) -> None:
    here = Dataset.open(original)
    assert there.info == here.info and there.stats == here.stats and there.tasks == here.tasks
    assert there.features == here.features and there.name == here.name
    assert [(e.length, e.task) for e in there.episodes] == [
        (e.length, e.task) for e in here.episodes
    ]
    keys = [c.feature for c in here.channels]
    for a, b in zip(here.episodes, there.episodes, strict=True):
        for key, values in here.read_columns(a, keys).items():
            np.testing.assert_array_equal(values, there.read_columns(b, keys)[key])
    for a, b in zip(show(here, [0, 2, 1]), show(there, [0, 2, 1]), strict=True):
        assert not a.errors and not b.errors
        for key in a.pictures:
            np.testing.assert_array_equal(a.pictures[key], b.pictures[key])


def test_opening_reads_what_describes_it_and_nothing_else(there: Dataset, hub: FarHub) -> None:
    assert hub.read and all(name.startswith("meta/") for name, _, _ in hub.read)


def test_only_what_is_looked_at_is_fetched(
    hub: FarHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = demo.create(tmp_path / "long", (400, 500, 450), per_file=3)
    hub.add("somebody/long", root)
    monkeypatch.setattr(Hub, "block", 8192)  # the pictures are small
    monkeypatch.setattr("lazylerobot.media.decoder.STAY", 0.05)
    with closing(Hub("somebody/long")) as source:
        dataset = open_dataset(source.root)
        files, videos = dataset.root.files, dataset.episodes[1].videos
        shown = threading.Event()
        decoder = Decoder(dataset, lambda frames: shown.set())
        sizes = dict.fromkeys(dataset.cameras, (64, 48))
        decoder.request(FrameRequest(1, 0, sizes, sizes))
        assert shown.wait(10)
        parts = [VideoSource(video, dataset.fps).part() for video in videos.values()]
        wanted = {(p.path, i) for p in parts if p for i in range(p.first, p.last + 1)}
        until(lambda: wanted <= files._blocks.keys(), 30)  # somebody stays, so all of it comes
        decoder.stop()
        decoder._thread.join(10)
        for block in list(files._blocks.values()):
            block.result()
        for video in videos.values():
            name = str(video.path.relative_to(dataset.root))
            size = (root / name).stat().st_size
            read = [(first, last) for n, first, last in hub.read if n == name]
            assert len(set(read)) == len(read)  # nothing twice
            assert size / 5 < sum(last - first + 1 for first, last in read) < size * 0.7
        before = len(hub.read)
        assert not show(dataset, [1], stay=0.2)[0].errors
        assert len(hub.read) == before  # and it is not fetched again
    assert not (tmp_path / "lerobot").exists()  # nothing is left on the disk


def test_addresses_are_good_for_a_while(
    hub: FarHub, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Hub, "block", 2048)
    hub.add(NAME, original)
    with closing(Hub(NAME)) as source:
        dataset = open_dataset(source.root)
        path = dataset.episodes[0].videos[dataset.cameras[0]].path
        with path.open() as file:
            begin = file.read(3000)
            hub.over = hub.given
            assert begin + file.read() == (original / path.relative_to(source.root)).read_bytes()
        assert hub.refused and hub.given == hub.over + 1  # one new address, for all who read
        hub.over = hub.given
        assert not any(frames.errors for frames in show(dataset, [0, 1, 2, 3]))


def test_asking_for_an_address_only_once(there: Dataset, hub: FarHub) -> None:
    hub.asked.clear()
    show(there, [0, 1, 2])
    assert len(hub.asked) == len(there.cameras) and all(a.startswith("HEAD") for a in hub.asked)


def test_only_the_hub_is_told_who_the_user_is(
    hub: FarHub, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub.add(NAME, original)
    hub.private.add(NAME)
    hub.gated.add(NAME)
    monkeypatch.setenv("HF_TOKEN", hub.token)
    with closing(Hub(NAME)) as source:
        assert not show(open_dataset(source.root), [0])[0].errors
    assert hub.read and not hub.told


@pytest.mark.parametrize("has_files", [True, False])
def test_a_mirror(
    hub: FarHub, original: Path, monkeypatch: pytest.MonkeyPatch, has_files: bool
) -> None:
    monkeypatch.setenv("HF_TOKEN", hub.token)
    itself = FarHub()
    itself.add(NAME, original)
    hub.is_mirror, hub.moved_to = has_files, "" if has_files else itself.endpoint
    hub.add(NAME, original)
    with closing(itself), closing(Hub(NAME)) as source:
        dataset = open_dataset(source.root)
        assert not show(dataset, [2])[0].errors
        assert len(dataset.read_columns(dataset.episodes[3], ["action"])["action"]) == 50
        assert not hub.read and bool(itself.read) != has_files
        assert hub.users == {f"Bearer {hub.token}"} and itself.users <= {None}  # nobody else


def test_the_version_that_lerobot_takes(hub: FarHub, original: Path, tmp_path: Path) -> None:
    newer = Path(shutil.copytree(original, tmp_path / "newer"))
    hub.add(NAME, newer, "main")
    hub.add(NAME, tmp_path, "v2.1")
    assert Hub(NAME).commit == commit_of(newer)
    hub.add(NAME, original, "v3.0")
    assert Hub(NAME).commit == commit_of(original)


def test_marks_are_for_one_version(hub: FarHub, original: Path, tmp_path: Path) -> None:
    def marks(hub: Hub) -> EditSession:
        dataset = open_dataset(hub.root)
        lengths = [e.length for e in dataset.episodes]
        return EditSession.for_dataset(dataset.root, lengths, dataset.fingerprint())

    hub.add(NAME, original)
    with closing(Hub(NAME)) as source:
        marks(source).apply(1, EpisodeEdit(deleted=True))
        assert marks(source).get(1).deleted
    hub.add(NAME, Path(shutil.copytree(original, tmp_path / "newer")))
    with closing(Hub(NAME)) as source:
        assert not marks(source).dirty


def test_the_network_comes_back(there: Dataset, hub: FarHub) -> None:
    hub.is_down = True
    broken = show(there, [0])[0]
    assert len(broken.errors) == len(there.cameras)
    assert all("cannot be reached" in error for error in broken.errors.values())
    with pytest.raises(ConnectionLost):
        there.read_columns(there.episodes[0], ["action"])
    hub.is_down = False
    until(lambda: not show(there, [0])[0].errors)
    assert len(there.read_columns(there.episodes[0], ["action"])["action"]) == 40


def test_a_folder_that_cannot_be_listed(there: Dataset, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        raise HTTPError("no route to host")

    data = there.root / "data"
    assert [path.name for path in data.iterdir()] == ["chunk-000"]
    monkeypatch.setattr("huggingface_hub.HfApi.list_repo_tree", fail)
    assert [path.name for path in data.iterdir()] == ["chunk-000"]  # it is known already
    with pytest.raises(ConnectionLost, match="cannot be reached: no route to host"):
        list((data / "chunk-000").iterdir())


def test_nobody_waits_after_it_is_closed(
    hub: FarHub, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub.add(NAME, original)
    source, goes_on = Hub(NAME), threading.Event()
    monkeypatch.setattr(source, "_part", lambda *_: goes_on.wait(20))
    under_way = [source.read(b"a", n, 1) for n in range(40)]  # more than there are threads
    source.close()
    for answer in [*under_way, source.read(b"a", 0, 1)]:
        with pytest.raises(ConnectionLost):
            answer.result()
    goes_on.set()


def until(condition: Callable[[], bool], seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.02)


# --- the command line


def start(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> tuple[int, list[str]]:
    """Start the program as in a terminal. Also tells which datasets were shown."""
    shown: list[str] = []

    def run(app: LazyLeRobot) -> None:
        shown.append(f"{app.host}|{app.dataset.root}|{app.can_go_back}")

    monkeypatch.setattr(LazyLeRobot, "run", run)
    monkeypatch.setattr("lazylerobot.media.terminal.detect", lambda images: Terminal("blocks"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    return cli.main(arguments), shown


@pytest.mark.parametrize("option", ["--repo-id", "--repo_id"])
def test_by_name(hub: FarHub, original: Path, monkeypatch: pytest.MonkeyPatch, option: str) -> None:
    hub.add(NAME, original)
    assert start(monkeypatch, option, NAME) == (0, [f"the Hugging Face Hub|/{NAME}|False"])


def test_the_copy_on_this_computer_comes_first(
    hub: FarHub, original: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Path(shutil.copytree(original, tmp_path / "lerobot" / NAME))
    assert start(monkeypatch, "--repo-id", NAME) == (0, [f"|{here}|False"])
    assert not hub.asked  # it works without the Hub, too
    (here / ".cache/huggingface/download").mkdir(parents=True)  # LeRobot would get it again
    assert copy_here(NAME) is None


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("somebody/gone", "there is no dataset somebody/gone on the Hugging Face Hub, or it is"),
        ("somebody/private", "it is private. To see it then, log in first: hf auth login"),
        ("somebody/gated", "/datasets/somebody/gated, and log in first: hf auth login"),
        ("somebody/pictures", "hf://datasets/somebody/pictures is not a LeRobot dataset"),
        ("somebody/old", "hf://datasets/somebody/old has format v2.1; only v3.0 is supported"),
        ("somebody/empty", "there is nothing in it yet"),
        ("../../etc", "../../etc is not the name of a dataset on the Hugging Face Hub"),
        ("down", "the Hugging Face Hub"),
    ],
)
def test_what_cannot_be_opened(
    hub: FarHub,
    original: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    message: str,
) -> None:
    (tmp_path / "pictures" / "cats").mkdir(parents=True)
    old = Path(shutil.copytree(original, tmp_path / "old"))
    (old / "meta/info.json").write_text('{"codebase_version": "v2.1"}')
    for one, folder in {"private": original, "gated": original, "old": old}.items():
        hub.add(f"somebody/{one}", folder)
    hub.add("somebody/pictures", tmp_path / "pictures")
    hub.versions["somebody/empty"] = {}
    hub.private.add("somebody/private")
    hub.gated.add("somebody/gated")
    hub.is_down = name == "down"
    assert start(monkeypatch, "--repo-id", name) == (1, [])
    said = capsys.readouterr().err
    assert said.startswith("lazylerobot: ") and message in said and said.count("\n") == 1


# --- saving


def test_what_is_known_before_saving(there: Dataset, original: Path, tmp_path: Path) -> None:
    around, here = look_around(there.root), Surroundings(original)
    assert around.host == "" and around.can_save == here.can_save  # the work is done here
    assert not around.is_replaceable and not around.nearby
    assert around.size == around.to_download == here.size and here.to_download == 0
    assert around.video_sizes == here.video_sizes
    assert around.new_name("_edited") == str(tmp_path / "lerobot" / f"{NAME}_edited")


def test_which_tools_fit(there: Dataset, original: Path) -> None:
    no_copy = {t.key for t in tools_for(there) if t.why_not == "save a copy first"}
    assert no_copy == {"unused", "upload"}
    assert not any(t.why_not == "save a copy first" for t in tools_for(Dataset.open(original)))


EDITS = {0: EpisodeEdit(start=3, end=31), 1: EpisodeEdit(deleted=True), 2: EpisodeEdit(task="new")}


def curves(root: Path) -> list[Any]:
    dataset = Dataset.open(root)
    return [
        (e.length, e.task, dataset.read_columns(e, ["action"])["action"].tolist())
        for e in dataset.episodes
    ]


@needs_lerobot
def test_it_saves_the_same_as_from_a_copy(there: Dataset, original: Path, tmp_path: Path) -> None:
    target = tmp_path / "saved"
    *steps, result = saving.SaveTask(there.root, EDITS, target, tmp_path / "log").run()
    saving.save(original, EDITS, tmp_path / "expected")
    assert isinstance(result, saving.SaveResult) and result.path == target
    assert not isinstance(result.path, RemotePath) and result.backup is None
    assert curves(target) == curves(tmp_path / "expected")
    a, b = Dataset.open(target), Dataset.open(tmp_path / "expected")
    for one, other in zip(show(a, [0, 1, 2]), show(b, [0, 1, 2]), strict=True):
        for key in one.pictures:
            np.testing.assert_array_equal(one.pictures[key], other.pictures[key])
    assert any(str(step).startswith("Downloading: ") for step in steps)
    # What was downloaded is where LeRobot looks for it, and is not downloaded again.
    assert (tmp_path / "lerobot/hub/datasets--somebody--demo/snapshots").is_dir()
    parts = Split({"train": (0, 1), "val": (2, 3)})
    task = saving.SaveTask(there.root, {}, tmp_path / "parts", tmp_path / "log", parts)
    *steps, result = task.run()
    assert not any(str(step).startswith("Downloading") for step in steps)
    assert Dataset.open(tmp_path / "parts" / "val").total_frames == 80


@needs_lerobot
def test_cancelling_the_download(
    there: Dataset, hub: FarHub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    task = saving.SaveTask(there.root, EDITS, tmp_path / "x" / "saved", tmp_path / "log")
    with pytest.raises(saving.Cancelled):
        for step in task.run():
            assert str(step).startswith("Downloading: ")
            assert task.cancel()
    assert not (tmp_path / "x").exists()


def test_the_version_that_is_shown_is_the_one_that_is_saved(there: Dataset, original: Path) -> None:
    assert told(there.root) == f"hf://datasets/{NAME}@{commit_of(original)}"
    assert told(original) == str(original)


# --- the screen


def text(app: App[None]) -> str:
    return "\n".join(str(static.content) for static in app.screen.query(Static))


async def screen(pilot: Pilot[None], kind: type, seconds: float = 20) -> Any:
    """Wait for a dialog, and for what is written in it."""
    async with asyncio.timeout(seconds):
        while not (isinstance(pilot.app.screen, kind) and text(pilot.app)):
            await asyncio.sleep(0.02)
    await pilot.pause()
    return pilot.app.screen


@pytest.fixture
def lerobot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("lazylerobot.backends.lerobot.is_available", lambda: True)


@pytest.mark.usefixtures("lerobot")
async def test_looking_marking_and_what_cannot_be_done(there: Dataset, tmp_path: Path) -> None:
    app = LazyLeRobot(there, Terminal("blocks"))
    async with app.run_test(size=(120, 50)) as pilot:
        async with asyncio.timeout(10):
            while not (app.curves._curves and app.shown_frames):
                await asyncio.sleep(0.02)
        assert "demo\non the Hugging Face Hub\n4 episodes" in str(app.overview.content)
        await pilot.press("down", "d", "ctrl+s")
        await screen(pilot, MessageDialog)
        assert f"hf://datasets/{NAME}\ncannot be replaced. Use w (save as)." in text(app)
        await pilot.press("escape", "w")
        dialog = await screen(pilot, TextDialog)
        assert dialog.query_one(Input).value == str(tmp_path / "lerobot" / f"{NAME}_edited")
        assert "MB) is downloaded first" in text(app) and " on the" not in text(app)
        await pilot.press("escape", "m")
        menu = (await screen(pilot, ToolMenu)).query_one(OptionList)
        disabled = {option.id for option in menu.options if option.disabled}
        assert {"unused", "upload"} <= disabled
        await pilot.press("escape")
        for key in ("merge", "split", "remove", "reencode", "stats"):
            await pilot.press("m")
            menu = (await screen(pilot, ToolMenu)).query_one(OptionList)
            menu.highlighted = menu.get_option_index(key)
            await pilot.press("enter")
            dialog = await screen(pilot, DIALOGS[key])
            assert isinstance(dialog, OperationDialog) and not dialog.query("#replace")
            target = dialog.query_one("#target", Input).value
            assert target == f"{tmp_path / 'lerobot' / NAME}{dialog.SUFFIX}"
            assert "is downloaded first" in text(app)
            await pilot.press("escape")
        await pilot.press("m")
        menu = (await screen(pilot, ToolMenu)).query_one(OptionList)
        menu.highlighted = menu.get_option_index("info")
        await pilot.press("enter")
        await screen(pilot, MessageDialog)
        assert f"hf://datasets/{NAME}" in text(app) and " MB" in text(app)


async def test_episodes_that_are_hardly_there(hub: FarHub, tmp_path: Path) -> None:
    """As in lerobot/svla_so100_stacking: recordings that were broken off at once."""
    hub.add(NAME, demo.create(tmp_path / "short", (40, 1, 14), per_file=3))
    with closing(Hub(NAME)) as source:
        app = LazyLeRobot(open_dataset(source.root), Terminal("blocks"))
        async with app.run_test(size=(120, 40)) as pilot:
            for index, last in ((1, 0), (2, 13)):
                await pilot.press("down")
                async with asyncio.timeout(10):
                    while not app.curves._curves:
                        await asyncio.sleep(0.02)
                await pilot.press("space", "space", "full_stop", "shift+right", "end", "i", "o")
                assert app.episode == index and app.frame == last
                start, end = app.session.kept(index)
                assert end - start == min(2, last + 1)  # it does not get shorter than that
                await pilot.press("x", "d")
                assert app.session.get(index) == EpisodeEdit(deleted=True)


async def test_waiting_for_the_curves(there: Dataset, monkeypatch: pytest.MonkeyPatch) -> None:
    goes_on, read = threading.Event(), Dataset.read_columns

    def slowly(*arguments: Any) -> Any:
        assert goes_on.wait(10)
        return read(*arguments)

    def fail(*_: Any) -> None:
        raise OSError("no answer")

    monkeypatch.setattr(Dataset, "read_columns", slowly)
    app = LazyLeRobot(there, Terminal("blocks"))

    async def says(what: str) -> None:
        async with asyncio.timeout(10):
            while what not in app.curves._legend(80).text:
                await asyncio.sleep(0.02)

    async with app.run_test(size=(120, 40)) as pilot:
        await says("getting the curves ...")
        goes_on.set()
        await says("gripper")
        monkeypatch.setattr(Dataset, "read_columns", fail)
        await pilot.press("down")
        await says("the curves cannot be read")


@needs_lerobot
async def test_saving_from_the_screen(there: Dataset, tmp_path: Path) -> None:
    app = LazyLeRobot(there, Terminal("blocks"))
    async with app.run_test(size=(120, 50)) as pilot:
        await pilot.press("down", "d", "w")
        await screen(pilot, TextDialog)
        await pilot.press("enter")
        await screen(pilot, MessageDialog, seconds=90)
        target = tmp_path / "lerobot" / f"{NAME}_edited"
        assert f"Saved {target}\n3 episodes, 120 frames, checked." in text(app)
        assert app.dataset.root == target and app.host == "" and not app.session.dirty
        assert "Hub" not in str(app.overview.content)
        await pilot.press("escape", "d", "ctrl+s")  # from now on, it is like any other
        await screen(pilot, ConfirmDialog)
        assert f"Replace {target}?" in text(app)
    assert copy_here(f"{NAME}_edited") == target


async def test_a_step_that_says_how_far_it_is(there: Dataset) -> None:
    app = LazyLeRobot(there, Terminal("blocks"))
    async with app.run_test() as pilot:
        dialog = ProgressDialog("Writing", lambda: True)
        app.push_screen(dialog)
        await pilot.pause()
        for step in ("Downloading: 0 of 9 MB", "Downloading: 8.5 of 9 MB", "Checking"):
            dialog.add(step)
        assert [step for step, _ in dialog._steps] == ["Downloading: 8.5 of 9 MB", "Checking"]
