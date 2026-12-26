"""The filter on the screen. What matters most: marks go to the episode that is shown."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from test_app import drag, original, running, until  # noqa: F401
from test_tools import choose
from textual.pilot import Pilot
from textual.widgets import Input, Static

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit.operations import Merge
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.edit.upload import Upload
from lazylerobot.tui.app import LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog, MessageDialog
from lazylerobot.tui.timeline import ScrubBar
from lazylerobot.tui.tools import SplitDialog

needs_lerobot = pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")

STACK = "task LIKE '%stack%'"  # episodes 1 and 3


async def write(app: LazyLeRobot, pilot: Pilot[None], condition: str) -> None:
    """Open the line and write, without pressing enter."""
    await pilot.press("slash")
    app.filter_bar.query_one(Input).value = condition
    await pilot.pause()


async def filter_by(app: LazyLeRobot, pilot: Pilot[None], condition: str) -> None:
    await write(app, pilot, condition)
    await pilot.press("enter")
    await pilot.pause()


def lines(app: LazyLeRobot) -> list[int]:
    """The numbers that can be read in the list."""
    options = (app.episodes.get_option_at_index(n) for n in range(app.episodes.option_count))
    return [int(str(option.prompt).split()[0]) for option in options]


def said(app: LazyLeRobot, name: str) -> str:
    return str(app.filter_bar.query_one(f"#{name}", Static).render())


async def test_writing_a_filter(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        assert not app.filter_bar.display
        await pilot.press("slash", *"deleted", "x", "i", "d")
        assert not app.session.dirty and app.filter_bar.query_one(Input).value == "deletedxid"
        assert said(app, "found") == "no such column: deletedxid"
        assert "bad_end label" in said(app, "hint")
        await pilot.press("enter")
        assert not app.condition and app.filter_bar.has_class("edited")  # it is asked again
        app.filter_bar.query_one(Input).value = "deleted"
        await pilot.pause()
        assert said(app, "found") == "0 of 4 episodes"
        await pilot.press("enter")
        await pilot.pause()
        assert "nothing to show" in said(app, "found") and lines(app) == [0, 1, 2, 3]
        app.filter_bar.query_one(Input).value = "where episode > 1"
        await pilot.press("enter")
        await pilot.pause()
        assert app.condition == "episode > 1" and lines(app) == [2, 3]
        assert app.episode == 2 and app.focused is None
        assert said(app, "found") == "2 of 4 episodes"
        await pilot.press("escape")
        assert not app.condition and lines(app) == [0, 1, 2, 3] and app.episode == 2
        assert not app.filter_bar.display


async def test_giving_up_keeps_the_filter_in_use(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await filter_by(app, pilot, STACK)
        await write(app, pilot, "deleted")
        await pilot.press("escape")
        assert app.condition == STACK and lines(app) == [1, 3]
        assert app.filter_bar.query_one(Input).value == STACK
        assert said(app, "found") == "2 of 4 episodes"
        await filter_by(app, pilot, "")
        assert not app.condition and lines(app) == [0, 1, 2, 3]


async def test_clicking_elsewhere_while_writing(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await write(app, pilot, STACK)
        await pilot.click("#episodes", offset=(6, 2))
        assert app.episode == 2 and lines(app) == [0, 1, 2, 3]
        app.set_focus(None)
        await pilot.press("escape")
        assert not app.filter_bar.display and not app.condition
        await filter_by(app, pilot, STACK)
        assert lines(app) == [1, 3]


async def test_what_is_done_to_all_episodes_says_so(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "b")  # 0 and 1
        assert "n shows them" in app._notes() and "filter" not in app._notes()
        await filter_by(app, pilot, STACK)
        text = app._upload_text(Upload("me/towels"), None, 0, 1000)
        assert "2 episodes are still flagged" in text and "the filter hides some" in text
        assert "this is about all 4 episodes" in text


async def test_marks_go_to_the_episode_that_is_shown(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await filter_by(app, pilot, STACK)
        assert lines(app) == [1, 3] and app.episode == 1 and app.episodes.highlighted == 0
        await pilot.press("down", "d")
        assert app.episode == 3 and app.session.edits == {3: EpisodeEdit(deleted=True)}
        assert "✗" in str(app.episodes.get_option_at_index(1).prompt)
        await pilot.press("down")  # that was the last one
        assert app.episode == 3
        await pilot.click("#episodes", offset=(6, 0))
        assert app.episode == 1
        await pilot.press("right", "right", "i")
        assert app.session.get(1) == EpisodeEdit(start=2)
        width = app.query_one(ScrubBar).size.width
        await drag(pilot, ScrubBar, (width - 1, 1), (width // 2, 1))
        assert app.session.get(1).end is not None
        assert set(app.session.edits) == {1, 3}
        await pilot.press("escape")
        assert [line for line in lines(app) if app.session.get(line) != EpisodeEdit()] == [1, 3]
        assert "✂" in str(app.episodes.get_option_at_index(1).prompt)


async def test_the_list_follows_an_order(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await filter_by(app, pilot, "ORDER BY seconds")
        assert lines(app) == [2, 0, 3, 1] and app.episode == 0
        await pilot.press("down", "d", "down", "b")
        assert app.episode == 1
        assert app.session.edits.keys() == {3} and app.session.flags.keys() == {1}
        await pilot.press("up", "up", "up")
        assert app.episode == 2


async def test_episodes_stay_while_they_are_worked_on(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "j", "b", "k")  # 0 and 2
        await filter_by(app, pilot, "bad_start")
        assert lines(app) == [0, 2] and app.episode == 2
        await pilot.press("n")
        assert app.episode == 0
        await pilot.press("right", "i")
        assert lines(app) == [0, 2] and not app.session.flags_of(0)
        await pilot.press("n")
        assert app.episode == 2
        await filter_by(app, pilot, "bad_start")
        assert lines(app) == [2]


async def test_flags_that_are_hidden_are_passed_over(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "e", "b", "e")  # 0 to 3
        await filter_by(app, pilot, "episode IN (0, 3)")
        await pilot.press("home", "n")
        assert (app.episode, app.frame) == (3, 49)
        await pilot.press("n")
        assert app.episode == 0
        await pilot.press("N")
        assert (app.episode, app.frame) == (3, 49)
        await filter_by(app, pilot, "NOT flagged OR episode = 2")
        await pilot.press("n", "n")
        assert app.episode == 2


async def test_undoing_shows_what_is_hidden(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("down", "down", "d")
        await filter_by(app, pilot, STACK)
        assert app.episode == 1
        await pilot.press("u")
        assert app.episode == 2 and not app.session.dirty and app.episodes.highlighted is None
        assert "hidden by the filter" in str(app.status.render())
        await pilot.press("d")
        assert app.session.edits.keys() == {2} and lines(app) == [1, 3]
        await pilot.press("down")
        assert app.episode == 3
        await pilot.press("u", "up")
        assert app.episode == 1


async def test_marking_all_that_are_shown(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("D")
        assert not app.session.dirty  # not without a filter
        await pilot.press("down", "d")
        await filter_by(app, pilot, STACK)
        await pilot.press("D")
        assert {i for i in range(4) if app.session.get(i).deleted} == {1, 3}
        await pilot.press("u")
        assert app.session.edits == {1: EpisodeEdit(deleted=True)}
        await pilot.press("D", "D")
        assert not app.session.dirty
        await pilot.press("D")
        await filter_by(app, pilot, "NOT deleted")
        assert lines(app) == [0, 2]
        await pilot.press("D")  # nothing would be left
        assert {i for i in range(4) if app.session.get(i).deleted} == {1, 3}


async def test_changing_what_is_shown(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await filter_by(app, pilot, "episode IN (0, 1)")
        await pilot.press("T")
        await until(lambda: bool(app.screen.query("TasksDialog Input")))
        app.screen.query_one(Input).value = "fold the towel"
        await pilot.press("enter")
        await until(lambda: app.session.dirty)
        assert {i: e.task for i, e in app.session.edits.items()} == dict.fromkeys(
            (0, 1), "fold the towel"
        )
        await pilot.press("u", "I")
        await until(lambda: bool(app.screen.query("CutDialog Input")))
        app.screen.query_one(Input).value = "8"
        await pilot.press("enter")
        await until(lambda: app.session.dirty)
        assert app.session.edits == dict.fromkeys((0, 1), EpisodeEdit(start=8))


@needs_lerobot
async def test_writing_what_is_shown_to_a_new_dataset(dataset: Path, tmp_path: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("down", "down", "down", "d")
        await filter_by(app, pilot, "episode <> 1 ORDER BY seconds")
        await choose(app, pilot, "split", SplitDialog)
        field = app.screen.query_one("#parts", Input)
        assert field.value == "selected 0 2"  # 3 is to be deleted
        field.focus()
        await pilot.press("enter")
        await until(lambda: isinstance(app.screen, MessageDialog), 60)
        assert app.dataset.root == dataset and app.session.get(3).deleted
        assert app.condition and lines(app) == [2, 0, 3]
    written = Dataset.open(tmp_path / "demo_split/selected")
    assert [episode.length for episode in written.episodes] == [40, 30]


async def save(app: LazyLeRobot, pilot: Pilot[None]) -> None:
    await pilot.press("ctrl+s")
    await until(lambda: isinstance(app.screen, ConfirmDialog))
    assert not app.condition or "about all" in str(app.screen.query_one(Static).render())
    await pilot.press("y")
    await until(lambda: isinstance(app.screen, MessageDialog), 60)
    await pilot.press("escape")
    await pilot.pause()


@needs_lerobot
async def test_the_same_episodes_are_shown_after_saving(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("d")
        await filter_by(app, pilot, "episode BETWEEN 2 AND 3 ORDER BY seconds DESC")
        lengths = [app.dataset.episodes[index].length for index in lines(app)]
        await save(app, pilot)
        assert lines(app) == [2, 1]  # they were 3 and 2
        assert [app.dataset.episodes[index].length for index in lines(app)] == lengths
        await pilot.press("D")
        assert {n for n in range(3) if app.session.get(n).deleted} == {1, 2}
        await save(app, pilot)
        assert not app.condition and lines(app) == [0]  # none of them is left


@needs_lerobot
async def test_a_merged_dataset_is_shown_as_a_whole(dataset: Path, tmp_path: Path) -> None:
    second = Path(shutil.copytree(dataset, tmp_path / "second"))
    async with running(dataset) as (app, pilot):
        await filter_by(app, pilot, STACK)
        app._save(tmp_path / "both", Merge((second,)))
        await until(lambda: isinstance(app.screen, MessageDialog), 60)
        assert not app.condition and lines(app) == list(range(8))


async def test_without_a_filter_sqlite_is_not_needed(
    dataset: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("injected")

    monkeypatch.setattr("sqlite3.connect", broken)
    async with running(dataset) as (app, pilot):
        await pilot.press("down", "d")
        assert lines(app) == [0, 1, 2, 3] and app.session.get(1).deleted


async def test_labels(dataset: Path) -> None:
    records = [{"episode": n, "saved": "now", "label": ["failure", None][n % 2]} for n in range(4)]
    path = dataset / "meta/roboloom_episodes.jsonl"
    path.write_text("".join(json.dumps(record) + "\n" for record in records))
    async with running(dataset) as (app, pilot):
        assert "failure" in str(app.status.render())
        await filter_by(app, pilot, "label = 'failure'")
        assert lines(app) == [0, 2]
    path.write_bytes(b"\xff\xfe")
    async with running(dataset) as (app, pilot):  # it does not keep the dataset from opening
        assert lines(app) == [0, 1, 2, 3]
