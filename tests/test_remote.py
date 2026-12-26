"""Datasets on another computer: how they are found and read, and how little is sent."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pytest
from textual.widgets import OptionList

from lazylerobot import cli, demo
from lazylerobot.dataset.places import Folder, ThisComputer
from lazylerobot.dataset.reader import INFO, Dataset, DatasetError
from lazylerobot.edit.session import EditSession
from lazylerobot.media.decoder import Decoder, FrameRequest, FrameSet
from lazylerobot.media.terminal import Terminal
from lazylerobot.remote import files as remote_files
from lazylerobot.remote.files import BLOCK, Files, Part, RemotePath
from lazylerobot.remote.place import OtherComputer
from lazylerobot.remote.sftp import ConnectionLost
from lazylerobot.remote.ssh import CannotConnect, Connection, hosts, split_address
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import MessageDialog
from lazylerobot.tui.hosts import ChooseHost, fitting
from lazylerobot.tui.start import ChooseDataset

SERVERS = (
    "/usr/lib/openssh/sftp-server",
    "/usr/lib/ssh/sftp-server",
    "/usr/libexec/sftp-server",
    "/usr/libexec/openssh/sftp-server",
)
"""Where OpenSSH puts the program that serves files."""


@pytest.fixture
def far(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The home on a computer that is reached with a stand-in for ssh."""
    home = tmp_path / "far"
    home.mkdir()
    ssh = tmp_path / "bin" / "ssh"
    ssh.parent.mkdir()
    ssh.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).parent}/far_ssh.py" "$@"\n'
    )
    ssh.chmod(0o755)
    monkeypatch.setenv("PATH", str(ssh.parent), prepend=os.pathsep)
    monkeypatch.setenv("FAR_HOME", str(home))
    monkeypatch.setenv("FAR_LOG", str(tmp_path / "log"))
    return home


@pytest.fixture(params=["small", "openssh"])
def server(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if request.param == "openssh":
        found = next((path for path in SERVERS if os.path.exists(path)), None)
        if found is None:
            pytest.skip("OpenSSH's sftp-server is not installed")
        monkeypatch.setenv("FAR_SERVER", found)


@pytest.fixture
def place(far: Path) -> Iterator[OtherComputer]:
    connection = Connection("robot-pc")
    yield OtherComputer(connection)
    connection.close()


def what_was_read(far: Path) -> dict[str, set[int]]:
    """The blocks of each file that have been sent."""
    blocks: dict[str, set[int]] = {}
    for line in (far.parent / "log").read_text().splitlines():
        path, start, size = json.loads(line)
        blocks.setdefault(path, set()).update(range(start // BLOCK, -(-(start + size) // BLOCK)))
    return blocks


def until(condition: Callable[[], bool], seconds: float = 10) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.01)


# --- connecting


def test_names_from_the_configuration_of_ssh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".ssh" / "more").mkdir(parents=True)
    (tmp_path / ".ssh" / "more" / "b.conf").write_text("Host from-b\nInclude ../config\n")
    (tmp_path / ".ssh" / "more" / "a.conf").write_text('HOST="from a"\n')
    (tmp_path / ".ssh" / "config").write_text(
        "Host robot-pc gpu  # two of them\n  HostName 10.0.0.1\nInclude more/*.conf gone\n"
        "Host *.lab !not *\n  User ada\nhost = gpu last\nHostKeyAlias x\nMatch host y\n"
    )
    assert hosts() == ["robot-pc", "gpu", "from a", "from-b", "last"]
    assert hosts(tmp_path / "nothing") == []


def test_addresses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert split_address("robot-pc:data/x") == ("robot-pc", "data/x")
    assert split_address("ada@robot-pc:") == ("ada@robot-pc", "")
    assert split_address("data/a:b") is None
    assert split_address(":x") is None
    (tmp_path / "a:b").mkdir()
    assert split_address("a:b") is None  # it is here


def test_connections_that_fail(far: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[str] = []
    make = tempfile.mkdtemp
    monkeypatch.setattr(tempfile, "mkdtemp", lambda **k: made.append(make(**k)) or made[-1])
    with pytest.raises(CannotConnect, match="Could not resolve hostname nobody"):
        Connection("nobody")
    with pytest.raises(CannotConnect, match="does not let files be read"):
        Connection("no-files")
    with pytest.raises(CannotConnect, match="is not the name of a computer"):
        Connection("-oProxyCommand=touch /tmp/x")
    assert len(made) == 3 and not any(os.path.exists(folder) for folder in made)


def test_nothing_is_left_of_a_connection(far: Path) -> None:
    connection = Connection("robot-pc")
    assert connection._folder.stat().st_mode & 0o777 == 0o700
    master = connection._master
    assert master is not None and master.poll() is None
    connection.close()
    assert master.poll() is not None and not connection._folder.exists()


# --- folders


def test_folders_are_those_that_are_there(far: Path, server: None, place: OtherComputer) -> None:
    demo.create(far / "data" / "demo", (4, 5))
    for name in ("Raw", "my recordings", ".cache", "ärger"):
        (far / "data" / name).mkdir()
    (far / "data" / "notes.txt").touch()
    (far / "data" / "link").symlink_to(far / "data" / "demo")
    (far / "data" / "nowhere").symlink_to(far / "gone")
    data = PurePosixPath(far / "data")
    assert place.home() == PurePosixPath(far.resolve())
    assert place.folders(data) == ThisComputer().folders(data)
    assert Folder("demo", True) in place.folders(data) and Folder("link", True) in place.folders(
        data
    )
    for name in ("demo", "Raw", "link", "notes.txt", "nowhere", "gone"):
        assert place.find(data / name) == ThisComputer().find(data / name)
    with pytest.raises(FileNotFoundError):
        place.folders(data / "gone")


def test_a_folder_with_many_files(far: Path, server: None, place: OtherComputer) -> None:
    for number in range(300):
        (far / f"run-{number:03}").mkdir()
    assert [f.name for f in place.folders(place.home())] == [f"run-{n:03}" for n in range(300)]


# --- files


def test_a_path_that_is_not_here(far: Path, place: OtherComputer) -> None:
    (far / "a").write_text("over there")
    path = RemotePath(place.home(), files=place.files) / "a"
    assert path.read_text() == "over there" and path.is_file() and not path.is_dir()
    assert path.address == f"robot-pc:{far.resolve()}/a"
    assert not (path.parent / "b").exists()
    with pytest.raises(TypeError, match="is on another computer"):
        open(path)
    with pytest.raises(TypeError):
        os.path.exists(path)
    with pytest.raises(FileNotFoundError):
        (path.parent / "b").read_text()
    assert not hasattr(path, "write_text") and not hasattr(path, "unlink")


@pytest.mark.parametrize("most", ["1000000", "1000"])
def test_files_arrive_whole_and_once(far: Path, monkeypatch: pytest.MonkeyPatch, most: str) -> None:
    monkeypatch.setenv("FAR_MOST", most)  # a server may send less than it was asked for
    data = np.random.default_rng(1).bytes(5 * BLOCK + 17)
    (far / "a").write_bytes(data)
    (far / "empty").touch()
    connection = Connection("robot-pc")
    try:
        root = RemotePath(connection.sftp.real(".").result(), files=Files(connection.sftp, "x"))
        with (root / "a").open() as file:
            file.seek(3 * BLOCK - 5)
            assert file.read(20) == data[3 * BLOCK - 5 :][:20]
            assert file.seek(-7, os.SEEK_END) == len(data) - 7 and file.read() == data[-7:]
        assert (root / "a").read_bytes() == data and (root / "empty").read_bytes() == b""
        arrived = connection.sftp.received
        assert (root / "a").read_bytes() == data
        assert connection.sftp.received == arrived or most == "1000"
    finally:
        connection.close()


def test_only_so_much_is_kept(far: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(remote_files, "MOST_OPEN", 2)
    contents = {name: np.random.default_rng(n).bytes(3 * BLOCK) for n, name in enumerate("abcd")}
    for name, data in contents.items():
        (far / name).write_bytes(data)
    connection = Connection("robot-pc")
    try:
        files = Files(connection.sftp, "robot-pc", most=4 * BLOCK)
        root = RemotePath(connection.sftp.real(".").result(), files=files)
        for name in "abcdabdc":
            assert (root / name).read_bytes() == contents[name]
            assert len(files._blocks) <= 4 and len(files._handles) <= 2
        files.warm([str(root / name) for name in "abcd"])
        assert (root / "b").read_bytes() == contents["b"]
    finally:
        connection.close()


def test_what_has_changed_is_read_again(far: Path, place: OtherComputer) -> None:
    (far / "x").mkdir()
    (far / "x" / "a").write_text("old")
    (far / "xy").write_text("another")
    root = RemotePath(place.home(), files=place.files)
    assert (root / "x" / "a").read_text() == "old" and (root / "xy").read_text() == "another"
    (far / "x" / "a").write_text("newer")
    assert (root / "x" / "a").read_text() == "old"
    place.files.forget(str(root / "x"))
    assert (root / "x" / "a").read_text() == "newer"
    assert (str(root / "xy"), 0) in place.files._blocks


def test_losing_the_connection(far: Path, place: OtherComputer) -> None:
    (far / "a").write_bytes(bytes(9 * BLOCK))
    path = RemotePath(place.home(), files=place.files) / "a"
    file = path.open()
    assert file.read(3)
    place.files.sftp._process.kill()
    with pytest.raises(ConnectionLost, match="the connection is lost"):
        file.read()
    with pytest.raises(ConnectionLost):
        place.folders(place.home())
    with pytest.raises(ConnectionLost):
        place.open(place.home())


# --- datasets


@pytest.fixture
def pair(far: Path, original: Path, place: OtherComputer) -> tuple[Dataset, Dataset]:
    """The same dataset, read here and from there."""
    (far / "demo").symlink_to(original)
    return Dataset.open(original), place.open(place.home() / "demo")


def test_a_dataset_is_read_as_if_it_were_here(pair: tuple[Dataset, Dataset], server: None) -> None:
    here, there = pair
    assert there.info == here.info and there.stats == here.stats and there.tasks == here.tasks
    assert there.features == here.features and there.name == here.name
    assert [(e.length, e.task) for e in there.episodes] == [
        (e.length, e.task) for e in here.episodes
    ]
    keys = [c.feature for c in here.channels]
    for a, b in zip(here.episodes, there.episodes, strict=True):
        for key, values in here.read_columns(a, keys).items():
            np.testing.assert_array_equal(values, there.read_columns(b, keys)[key])
    assert there.fingerprint().split(":")[:2] == here.fingerprint().split(":")[:2]


def test_opening_reads_what_describes_it_and_nothing_else(
    pair: tuple[Dataset, Dataset], far: Path, original: Path
) -> None:
    read = what_was_read(far)
    assert read and all(Path(path).is_relative_to(original.resolve() / "meta") for path in read)


def test_no_dataset(far: Path, place: OtherComputer) -> None:
    (far / "raw").mkdir()
    with pytest.raises(DatasetError, match=f"no {INFO}"):
        place.open(place.home() / "raw")


def test_marks_are_kept_for_each_computer(pair: tuple[Dataset, Dataset]) -> None:
    names = [EditSession.for_dataset(d.root, [4], d.fingerprint()).path for d in pair]
    assert names[0] != names[1] and all(name is not None for name in names)


def show(dataset: Dataset, episodes: list[int], stay: float) -> list[FrameSet]:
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


def test_pictures_are_the_same(pair: tuple[Dataset, Dataset]) -> None:
    for a, b in zip(*(show(dataset, [0, 2, 1], 0) for dataset in pair), strict=True):
        assert not a.errors and not b.errors
        for key in a.pictures:
            np.testing.assert_array_equal(a.pictures[key], b.pictures[key])


@pytest.fixture(scope="module")
def long(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Episodes that take several blocks, all of them in one file for each camera."""
    root = tmp_path_factory.mktemp("long") / "long"
    return demo.create(root, (400, 500, 450), per_file=3)


def test_only_the_chosen_episode_is_sent(
    far: Path, long: Path, place: OtherComputer, monkeypatch: pytest.MonkeyPatch
) -> None:
    (far / "long").symlink_to(long)
    dataset = place.open(place.home() / "long")
    monkeypatch.setattr("lazylerobot.media.decoder.STAY", 0.05)
    parts: list[Part] = []
    fetch = place.files.fetch

    def noted(find: Callable[[], list[Part]] | None) -> Callable[[], list[Part]] | None:
        return find and (lambda: parts.extend(found := find()) or found)

    monkeypatch.setattr(place.files, "fetch", lambda find: fetch(noted(find)))
    show(dataset, [1], stay=1)
    until(lambda: len(parts) == len(dataset.cameras) and not place.files._ahead)
    read = what_was_read(far)
    for part in parts:
        blocks, whole = read[part.path], os.path.getsize(part.path) // BLOCK
        assert blocks >= set(range(part.first, part.last + 1))
        assert part.first > 0 and part.last < whole  # there is an episode on either side
        extra = blocks - set(range(part.first, part.last + 1))
        # The index, at the beginning or at the end, and the frame after the last one.
        assert all(i < 3 or i > whole - 3 or i <= part.last + 3 for i in extra), extra
    arrived = place.files.sftp.received
    show(dataset, [1], stay=0.2)
    assert place.files.sftp.received == arrived  # and it is not sent again


def test_episodes_that_are_passed_by(
    far: Path, long: Path, place: OtherComputer, monkeypatch: pytest.MonkeyPatch
) -> None:
    (far / "long").symlink_to(long)
    dataset = place.open(place.home() / "long")
    before = place.files.sftp.received
    show(dataset, [0, 1, 2], stay=0)
    whole = sum(p.stat().st_size for p in long.glob("videos/**/*.mp4"))
    assert place.files.sftp.received - before < whole / 3


def test_fetching_ahead_can_be_called_off(far: Path, place: OtherComputer) -> None:
    (far / "a").write_bytes(bytes(300 * BLOCK))
    path = str(place.home() / "a")
    place.files.fetch(lambda: [Part(path, 0, 299)])
    until(lambda: len(place.files._blocks) > 10)
    place.files.fetch(None)
    time.sleep(0.1)
    count = len(place.files._blocks)
    time.sleep(0.2)
    assert len(place.files._blocks) == count <= 300
    place.files.fetch(lambda: [Part(path, 290, 299)])
    until(lambda: (path, 299) in place.files._blocks)


# --- choosing a computer


def test_which_computers_fit() -> None:
    names = ["gpu-1", "robot-pc", "old-gpu", "GPU-2"]
    assert fitting(names, "") == names
    assert fitting(names, "gpu") == ["gpu-1", "GPU-2", "old-gpu"]
    assert fitting(names, "x") == []


def listed(app: ChooseHost) -> list[str]:
    return [str(option.prompt).strip() for option in app.query_one(OptionList).options]


@pytest.mark.parametrize(
    ("keys", "host"),
    [
        (["enter"], ""),
        (["down", "enter"], "robot-pc"),
        (["up", "enter"], "gpu"),
        ([*"gp", "enter"], "gpu"),
        ([*"r", "tab", "enter"], "robot-pc"),
        ([*"ada", "@", *"10", "enter"], "ada@10"),
        ([*"gpu", "down", "enter"], "gpu"),
        (["escape"], None),
        ([*"gpu", "escape", "enter"], ""),
        ([*"gpu", "escape", "escape"], None),
        (["ctrl+c"], None),
    ],
)
async def test_choosing_a_computer(keys: list[str], host: str | None) -> None:
    app = ChooseHost(["robot-pc", "gpu"], "It did not work")
    async with app.run_test() as pilot:
        assert listed(app) == ["This computer", "robot-pc", "gpu"]
        assert str(app.query_one("#problem").content) == "It did not work"  # type: ignore[attr-defined]
        await pilot.press(*keys)
        await pilot.pause()
    assert app.return_value == host and not app.is_running


class Script:
    """Runs the program without screens: what each of them would end with is written down."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *steps: object) -> None:
        self.steps, self.seen = list(steps), list[str]()
        for screen in (ChooseHost, ChooseDataset, LazyLeRobot):
            monkeypatch.setattr(screen, "run", self._run(screen.__name__))

    def _run(self, name: str) -> Callable[..., object]:
        def run(app: Any) -> object:
            step = self.steps.pop(0)
            if isinstance(app, ChooseHost):
                self.seen.append(f"host? {app._problem}".strip())
                return step
            if isinstance(app, ChooseDataset):
                self.seen.append(f"dataset? {app.place.name}:{app.here}")
                app.went_back = step == "back" and app.can_go_back
                return None if step in ("back", None) else app.place.open(app.here / str(step))
            self.seen.append(f"shows {app.host}:{app.dataset.name}")
            app.went_back = step == "back" and app.can_go_back
            return None

        return run


@pytest.fixture
def datasets(far: Path, original: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (far / "demo").symlink_to(original)
    monkeypatch.setattr("lazylerobot.remote.ssh.hosts", lambda: ["robot-pc"])
    monkeypatch.setattr(ThisComputer, "here", lambda self: PurePosixPath("/here"))
    return far.resolve()


def start(terminal: Terminal, target: str | None, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr("lazylerobot.media.terminal.detect", lambda images: terminal)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    return cli.main([] if target is None else [target])


def test_from_one_computer_to_another(datasets: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    steps = ["robot-pc", "demo", "back", "demo", "back", "back", "nobody", "", "back", None]
    script = Script(monkeypatch, *steps)
    assert start(Terminal("blocks"), None, monkeypatch) == 0
    assert script.seen == [
        "host?",
        f"dataset? robot-pc:{datasets}",
        "shows robot-pc:" + script.seen[2].split(":")[1],
        f"dataset? robot-pc:{datasets}",
        script.seen[2],
        f"dataset? robot-pc:{datasets}",
        "host?",
        "host? ssh: Could not resolve hostname nobody",
        "dataset? :/here",
        "host?",
    ]


def test_quitting_ends_it_at_once(datasets: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = Script(monkeypatch, "robot-pc", "demo", "quit")
    assert start(Terminal("blocks"), None, monkeypatch) == 0
    assert len(script.seen) == 3


def test_a_shell_over_ssh_is_never_asked_for_a_computer(
    datasets: Path, original: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = Script(monkeypatch, original, "back", "back")
    assert start(Terminal("blocks", remote=True), None, monkeypatch) == 0
    assert script.seen[0] == "dataset? :/here" and len(script.seen) == 3
    assert not any("host?" in line for line in script.seen)


@pytest.mark.parametrize("remote", [True, False])
def test_a_computer_on_the_command_line(
    datasets: Path,
    monkeypatch: pytest.MonkeyPatch,
    remote: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    terminal = Terminal("blocks", remote=remote)
    script = Script(monkeypatch, "back")
    assert start(terminal, "robot-pc:demo", monkeypatch) == 0
    assert len(script.seen) == 1 and script.seen[0].startswith("shows robot-pc:")
    script = Script(monkeypatch, "demo", "back", "back")
    assert start(terminal, "robot-pc:", monkeypatch) == 0
    assert [line.split(":")[0] for line in script.seen] == [
        "dataset? robot-pc",
        "shows robot-pc",
        "dataset? robot-pc",
    ]
    capsys.readouterr()
    assert start(terminal, "nobody:demo", monkeypatch) == 1
    assert start(terminal, "robot-pc:gone", monkeypatch) == 1
    said = capsys.readouterr().err
    assert "Could not resolve hostname nobody" in said and "is not a LeRobot dataset" in said


# --- the screen of a dataset


async def test_the_screen_of_a_dataset_there(pair: tuple[Dataset, Dataset]) -> None:
    here, there = pair
    app = LazyLeRobot(there, Terminal("blocks"), can_go_back=True)
    async with app.run_test(size=(120, 40)) as pilot:
        async with asyncio.timeout(10):
            while not (app.curves._curves and app.shown_frames):
                await asyncio.sleep(0.02)
        assert "on robot-pc" in str(app.overview.content)
        await pilot.press("down")
        async with asyncio.timeout(10):
            while not app.curves._curves:
                await asyncio.sleep(0.02)
        expected = here.read_columns(here.episodes[1], [app.chosen[0].feature])
        np.testing.assert_array_equal(
            app.curves._curves[0].values, expected[app.chosen[0].feature][:, app.chosen[0].dim]
        )
        await pilot.press("d")
        for key in ("ctrl+s", "w", "m"):
            await pilot.press(key)
            await pilot.pause()
            assert isinstance(app.screen, MessageDialog)
            assert "can only be looked at" in app.screen._text
            await pilot.press("escape")
        assert app.session.get(1).deleted
