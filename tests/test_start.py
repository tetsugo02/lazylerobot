"""Choosing a dataset in the program: the line, its commands and proposals, and coming back."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath

import pytest
from conftest import make_original
from textual.events import Key
from textual.pilot import Pilot
from textual.widgets import OptionList

from lazylerobot import cli
from lazylerobot.dataset.places import Folder, ThisComputer, resolve
from lazylerobot.dataset.reader import INFO, Dataset
from lazylerobot.media.terminal import Terminal
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog
from lazylerobot.tui.start import (
    INTRO,
    MOST,
    ChooseDataset,
    Line,
    matching,
    shared_beginning,
    shortened,
    split,
)

HOME = PurePosixPath("/home/ada")


@pytest.fixture(scope="session")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_original(tmp_path_factory, per_file=3)


# --- what is written


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("cd data", Line("cd", "data")),
        ("  ls   data/raw", Line("ls", "data/raw")),
        ("cd", Line("cd", "")),
        ("pwd", Line("pwd", "")),
        ("cdrom", Line("", "cdrom")),
        ("./cd", Line("", "./cd")),
        ("cd my data", Line("cd", "my data")),
        ("'/a b/c' ", Line("", "/a b/c")),
        ('cd "my da', Line("cd", "my da")),
        (r"cd my\ data", Line("cd", "my data")),
        ("rm -r data", Line("", "rm -r data")),
    ],
)
def test_reading_a_line(text: str, line: Line) -> None:
    assert Line.read(text) == line


@pytest.mark.parametrize(
    ("path", "parts"),
    [
        ("pick", ("", "pick")),
        ("data/pick", ("data/", "pick")),
        ("data/", ("data/", "")),
        ("/da", ("/", "da")),
        ("~", ("~/", "")),
        ("..", ("../", "")),
        ("../..", ("../../", "")),
        (".ca", ("", ".ca")),
    ],
)
def test_splitting_a_path(path: str, parts: tuple[str, str]) -> None:
    assert split(path) == parts


@pytest.mark.parametrize(
    ("path", "leads_to"),
    [
        ("data", "/mnt/disk/data"),
        ("..", "/mnt"),
        ("../../../..", "/"),
        ("/srv//data/./x/", "/srv/data/x"),
        ("//srv", "/srv"),
        ("~", "/home/ada"),
        ("~/data", "/home/ada/data"),
        ("~ada", "/mnt/disk/~ada"),
        ("", "/mnt/disk"),
    ],
)
def test_where_a_path_leads(path: str, leads_to: str) -> None:
    assert resolve(path, PurePosixPath("/mnt/disk"), HOME) == PurePosixPath(leads_to)


def test_which_folders_fit() -> None:
    folders = [Folder(name, False) for name in (".cache", "Data", "data-1", "data-2", "logs")]

    def fit(name: str) -> list[str]:
        return [folder.name for folder in matching(folders, name)]

    assert fit("") == ["Data", "data-1", "data-2", "logs"]
    assert fit("data") == ["data-1", "data-2"]
    assert fit("D") == ["Data"]
    assert fit("LO") == ["logs"]
    assert fit(".") == [".cache"]
    assert fit("x") == []
    assert shared_beginning(matching(folders, "da")) == "data-"
    assert shared_beginning(matching(folders, "")) == ""


def test_a_long_path_keeps_its_end() -> None:
    assert shortened(HOME, HOME) == "~"
    assert shortened(HOME / "data", HOME) == "~/data"
    assert shortened(PurePosixPath("/home/adam"), HOME) == "/home/adam"
    text = shortened(PurePosixPath("/mnt/a-disk-with-a-long-name/recordings/of-the-robot"), HOME)
    assert len(text) == 40 and text.startswith("…") and text.endswith("/of-the-robot")


# --- the folders of this computer


@pytest.fixture
def folders(original: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Some folders with datasets, and a home from which a link leads there."""
    data = tmp_path / "data"
    for name in ("demo", "demo-2", "old"):
        shutil.copytree(original, data / name)
    info = json.loads((data / "old" / INFO).read_text())
    (data / "old" / INFO).write_text(json.dumps(info | {"codebase_version": "v2.1"}))
    for name in ("my recordings/monday", "pictures", ".cache"):
        (data / name).mkdir(parents=True)
    (data / "notes.txt").touch()
    (data / "nowhere").symlink_to(tmp_path / "gone")
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "link").symlink_to(data)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return data


def test_the_folders_of_this_computer(folders: Path) -> None:
    place, home = ThisComputer(), PurePosixPath(folders.parent / "home")
    assert place.home() == home
    assert place.folders(PurePosixPath(folders)) == [
        Folder(".cache", False),
        Folder("demo", True),
        Folder("demo-2", True),
        Folder("my recordings", False),
        Folder("old", True),
        Folder("pictures", False),
    ]
    assert place.folders(home) == [Folder("link", False)]
    assert place.find(home / "link/demo") == Folder("demo", True)
    assert place.find(home / "link/notes.txt") is None
    with pytest.raises(FileNotFoundError):
        place.folders(home / "gone")


def test_it_starts_where_the_shell_is(folders: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    link = folders.parent / "home" / "link"
    monkeypatch.chdir(link)
    monkeypatch.setenv("PWD", str(link))
    assert ThisComputer().here() == PurePosixPath(link)
    monkeypatch.setenv("PWD", str(folders.parent))  # not true
    assert ThisComputer().here() == PurePosixPath(folders)


# --- the screen


Running = tuple[ChooseDataset, Pilot[Dataset]]


@asynccontextmanager
async def running(here: Path, place: ThisComputer | None = None) -> AsyncIterator[Running]:
    app = ChooseDataset(place or ThisComputer(), PurePosixPath(here))
    async with app.run_test(size=(100, 30)) as pilot:
        await ready(app, pilot)
        yield app, pilot


async def ready(app: ChooseDataset, pilot: Pilot[Dataset]) -> None:
    async with asyncio.timeout(10):
        await pilot.pause()
        while app.is_running and not (
            app._listed_for == app.line.value
            and all(w.is_finished for w in app.workers if w.group in ("lines", "read"))
        ):
            await asyncio.sleep(0.01)
        if app.is_running:
            await pilot.pause()


async def write(app: ChooseDataset, pilot: Pilot[Dataset], text: str, *keys: str) -> None:
    await pilot.press(*("space" if c == " " else c for c in text))
    for key in keys:
        await ready(app, pilot)
        await pilot.press(key)
    await ready(app, pilot)


def press_at_once(app: ChooseDataset, *keys: str) -> None:
    """Without waiting for one before the next, as the pilot does."""
    for key in keys:
        character = {"space": " "}.get(key, key if len(key) == 1 else None)
        app.post_message(Key(key, character))


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


def said(app: ChooseDataset) -> str:
    return "\n".join(line.text.rstrip() for line in app.said.lines)


def said_last(app: ChooseDataset, text: str) -> bool:
    """A path can be longer than a line, above all on macOS."""
    return "".join(said(app).split()).endswith("".join(text.split()))


def proposed(app: ChooseDataset) -> list[str]:
    options = app.query_one(OptionList).options
    return [str(option.prompt).strip() for option in options]


async def test_opening_a_dataset_by_its_path(folders: Path) -> None:
    async with running(folders.parent) as (app, pilot):
        await write(app, pilot, "data/demo", "enter")
    assert app.return_value is not None
    assert app.return_value.root == folders / "demo"  # and not demo-2, which begins alike
    assert app.here == PurePosixPath(folders)  # the next one is likely to be here


async def test_tab_completes(folders: Path) -> None:
    async with running(folders) as (app, pilot):
        assert proposed(app) == ["● demo", "● demo-2", "my recordings/", "● old", "pictures/"]
        await write(app, pilot, "d", "tab")
        assert app.line.value == "demo"
        assert proposed(app) == ["● demo", "● demo-2"]
        await write(app, pilot, "", "down", "tab")
        assert app.line.value == "demo-2"
        await pilot.press("escape")
        await write(app, pilot, "cd M", "tab", "tab")
        assert app.line.value == "cd my recordings/monday/"
        await write(app, pilot, "", "enter")
        assert app.here == PurePosixPath(folders / "my recordings" / "monday")


async def test_keys_that_arrive_all_at_once(folders: Path) -> None:
    """As over a slow connection. What is typed ahead is for the lines after this one."""
    async with running(folders.parent) as (app, _):
        press_at_once(app, *"cd", "space", *"da", "tab", "enter")
        press_at_once(app, *"cd", "space", *"my", "enter", *"pwd", "enter", *"later")
        await until(lambda: said_last(app, str(folders / "my recordings")))
        assert app.here == PurePosixPath(folders / "my recordings")
        assert app.line.value == "later"
    async with running(folders) as (app, _):
        press_at_once(app, *"de", "tab", "down", "enter")
        await until(lambda: not app.is_running)
    assert app.return_value is not None and app.return_value.root.name == "demo-2"


async def test_nothing_is_done_after_a_dataset_is_open(folders: Path) -> None:
    async with running(folders) as (app, _):
        press_at_once(app, *"demo", "enter", *"cd", "space", "~", "enter", *"old", "enter")
        press_at_once(app, *"link/demo", "tab", *"-2", "enter")
        await until(lambda: not app.is_running)
    assert app.return_value is not None and app.return_value.root.name == "demo"
    assert app.here == PurePosixPath(folders)


async def test_the_commands(folders: Path) -> None:
    home = folders.parent / "home"
    async with running(folders.parent) as (app, pilot):
        await write(app, pilot, "ls data", "enter")
        assert "● demo" in said(app) and "pictures/" in said(app)
        assert ".cache" not in said(app) and "notes.txt" not in said(app)
        await write(app, pilot, "cd", "enter")
        assert app.here == PurePosixPath(home)
        await write(app, pilot, "cd link", "enter")
        await write(app, pilot, "pwd", "enter")
        assert said_last(app, str(home / "link"))
        await write(app, pilot, "cd ..", "enter")  # out of the link, as in a shell
        assert app.here == PurePosixPath(home)
        await write(app, pilot, "link/pictures", "enter")  # a folder alone: go there
        assert app.here == PurePosixPath(home / "link" / "pictures")
        await write(app, pilot, "ls", "enter")
        assert said(app).splitlines()[-1] == "no folders"
        assert app.is_running and app.line.value == ""


async def test_there_are_no_other_commands(folders: Path) -> None:
    async with running(folders) as (app, pilot):
        await write(app, pilot, "rm -r demo", "enter")
        assert "There is no folder rm -r demo. The commands are cd, ls and pwd" in said(app)
        assert (folders / "demo").is_dir()
        assert app.line.value == "rm -r demo"  # to be corrected
        await write(app, pilot, "", "escape")
        await write(app, pilot, "cd nothing", "enter")
        assert said(app).endswith("There is no folder nothing")
        assert app.here == PurePosixPath(folders)


async def test_a_dataset_that_cannot_be_opened(folders: Path) -> None:
    (folders / "demo" / INFO).write_text("{")
    async with running(folders) as (app, pilot):
        await write(app, pilot, "old", "enter")
        assert "only v3.0 is supported" in " ".join(said(app).split())
        await write(app, pilot, "", "escape")
        await write(app, pilot, "demo", "enter")
        assert "is not valid JSON" in " ".join(said(app).split())
        shapeless = {"codebase_version": "v3.0", "features": {"x": {"dtype": "int64", "shape": 1}}}
        for text, why in (
            ("[]", "AttributeError"),
            ('{"codebase_version": "v3.0"}', "KeyError('features')"),
            (json.dumps(shapeless), "TypeError"),
        ):
            (folders / "demo" / INFO).write_text(text)
            await write(app, pilot, "", "enter")
            assert f"It cannot be opened: {why}" in said(app)
            assert app.is_running and app.line.value == "demo"
        await write(app, pilot, "-2", "enter")
    assert app.return_value is not None and app.return_value.root.name == "demo-2"


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
async def test_a_folder_that_cannot_be_read(folders: Path) -> None:
    (folders / "pictures").chmod(0)
    try:
        async with running(folders) as (app, pilot):
            await write(app, pilot, "ls pictures", "enter")
            assert "Permission denied" in said(app)
            assert app.is_running
    finally:
        (folders / "pictures").chmod(0o755)


async def test_choosing_from_the_list(folders: Path) -> None:
    async with running(folders) as (app, pilot):
        await write(app, pilot, "", "enter")  # nothing is written, nothing is chosen
        assert app.is_running and app.here == PurePosixPath(folders)
        await write(app, pilot, "", "up", "enter")
        assert app.here == PurePosixPath(folders / "pictures")
        await write(app, pilot, "cd ..", "enter")
        await pilot.click(OptionList, offset=(3, 1))
        await ready(app, pilot)
    assert app.return_value is not None and app.return_value.root.name == "demo-2"


@pytest.mark.parametrize("width", [40, 100])
async def test_it_fits_into_the_terminal(folders: Path, width: int) -> None:
    app = ChooseDataset(ThisComputer(), PurePosixPath(folders))
    async with app.run_test(size=(width, 24)) as pilot:
        await ready(app, pilot)
        await write(app, pilot, "ls", "enter")
        assert not app.said.show_horizontal_scrollbar
        assert (app.said.lines[0].text.rstrip() == INTRO) == (len(INTRO) <= width - 2)
        assert all(line.cell_length <= width - 2 for line in app.said.lines)
        for name in ("demo-2", "my recordings/", "old"):
            assert name in said(app)


async def test_escape_takes_back_what_is_written_and_then_ends(folders: Path) -> None:
    async with running(folders) as (app, pilot):
        await write(app, pilot, "cd demo", "escape")
        assert app.is_running and app.line.value == ""
        await pilot.press("escape")
    assert app.return_value is None and not app.is_running


async def test_too_many_folders_to_show(tmp_path: Path) -> None:
    for number in range(MOST + 7):
        (tmp_path / f"run-{number:04}").mkdir()
    async with running(tmp_path) as (app, pilot):
        assert proposed(app)[-1] == "... and 7 more"
        await write(app, pilot, "", "up", "enter")
        assert app.here == PurePosixPath(tmp_path / f"run-{MOST - 1:04}")


async def test_a_folder_that_never_answers(folders: Path) -> None:
    release = threading.Event()

    class Stuck(ThisComputer):
        def find(self, path: PurePosixPath) -> Folder | None:
            release.wait(30)
            return super().find(path)

    try:
        async with running(folders, Stuck()) as (app, pilot):
            await pilot.press(*"demo", "enter")
            await asyncio.sleep(0.1)
            await pilot.press("escape")  # gives up waiting
            await ready(app, pilot)
            assert app.is_running and said(app).endswith("given up")
            await pilot.press(*"demo", "enter", "ctrl+c")
            async with asyncio.timeout(2):
                while app.is_running:
                    await asyncio.sleep(0.01)
    finally:
        release.set()
    assert app.return_value is None


# --- going back to it


@pytest.mark.parametrize(
    ("can_go_back", "key", "went_back"),
    [(True, "q", True), (True, "ctrl+q", False), (True, "ctrl+c", False), (False, "q", False)],
)
async def test_leaving_a_dataset(
    dataset: Path, can_go_back: bool, key: str, went_back: bool
) -> None:
    app = LazyLeRobot(Dataset.open(dataset), Terminal("blocks"), can_go_back)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        shown = [b.binding.description for b in app.screen.active_bindings.values() if b.enabled]
        assert ("Back" in shown) == can_go_back
        await pilot.press("d", key)
        await pilot.pause()
        assert isinstance(app.screen, ConfirmDialog)
        await pilot.press("n")
        await pilot.pause()
        assert app.is_running and not app.went_back
        await pilot.press(key, "y")
        await pilot.pause()
    assert not app.is_running and app.went_back == went_back
    again = LazyLeRobot(Dataset.open(dataset), Terminal("blocks"))
    assert again.session.get(0).deleted


def test_one_dataset_after_the_other(
    folders: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    link = folders.parent / "home" / "link"
    monkeypatch.setattr(ThisComputer, "here", lambda self: PurePosixPath("/start"))
    chosen = iter([Dataset.open(folders / "demo"), Dataset.open(folders / "demo-2"), None])
    began: list[PurePosixPath] = []

    def choose(self: ChooseDataset) -> Dataset | None:
        began.append(self.here)
        self.here = PurePosixPath(link)
        return next(chosen)

    def show(self: LazyLeRobot) -> None:
        self.went_back, self.forget_pictures = self.can_go_back, f"<forget {self.dataset.name}>"
        if self.dataset.name == "demo-2":  # saved under another name
            self.dataset = Dataset.open(shutil.copytree(folders / "demo", folders / "x" / "new"))

    monkeypatch.setattr(ChooseDataset, "run", choose)
    monkeypatch.setattr(LazyLeRobot, "run", show)
    assert cli._choose(ThisComputer(), Terminal("blocks")) == (0, False)
    assert began == [PurePosixPath(p) for p in ("/start", link, folders / "x")]
    assert capsys.readouterr().out == "<forget demo><forget demo-2>"


def test_the_command_line(folders: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 1  # there is no terminal here
    assert "needs a terminal" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["--demo", str(folders / "demo")])
    assert "only one of these" in capsys.readouterr().err
