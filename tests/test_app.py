"""The program, driven by keys and mouse, without a terminal."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import pytest
from conftest import make_original
from textual.events import CursorPosition
from textual.pilot import Pilot
from textual.widget import Widget
from textual.widgets import Input, Static

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit import save as saving
from lazylerobot.edit.session import EpisodeEdit
from lazylerobot.media.decoder import FrameRequest, FrameSet
from lazylerobot.media.pacing import Pacer
from lazylerobot.media.terminal import ImageMode, Terminal
from lazylerobot.tui.app import HELP, LazyLeRobot
from lazylerobot.tui.dialogs import ConfirmDialog, MessageDialog
from lazylerobot.tui.timeline import CurvePanel, ScrubBar


@pytest.fixture(scope="session")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One dataset instead of two: a screen does not depend on how the files are laid out."""
    return make_original(tmp_path_factory, per_file=3)


Running = tuple[LazyLeRobot, Pilot[None]]


@asynccontextmanager
async def running(root: Path, images: ImageMode = "blocks") -> AsyncIterator[Running]:
    app = LazyLeRobot(Dataset.open(root), Terminal(images))
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        yield app, pilot


async def until(condition: Callable[[], bool], seconds: float = 10) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


async def drag(
    pilot: Pilot[None], widget: type[ScrubBar] | type[CurvePanel], *points: tuple[int, int]
) -> None:
    await pilot.mouse_down(widget, offset=points[0])
    for point in points[1:]:
        await pilot.hover(widget, offset=point)
    await pilot.mouse_up(widget, offset=points[-1])
    await pilot.pause()


async def test_keys_move_and_cut(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("greater_than_sign", "full_stop", "comma", "right", "i")
        assert app.frame == 11
        assert app.edit == EpisodeEdit(start=11)
        await pilot.press("shift+right", "o")
        assert app.session.kept(0) == (11, 22)
        await pilot.press("end")
        assert app.frame == 21
        await pilot.press("home")
        assert app.frame == 11
        await pilot.press("u", "u", "u")
        assert not app.session.dirty


async def test_episodes_deletion_and_reset(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("down", "j", "d")
        assert app.episode == 2 and app.edit.deleted
        await pilot.press("k")
        assert app.episode == 1
        await pilot.press("u")
        assert app.episode == 2 and not app.session.dirty
        await pilot.press("shift+right", "i", "x")
        assert not app.session.dirty


async def test_dragging_the_playhead(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        width = app.query_one(ScrubBar).size.width
        await drag(pilot, ScrubBar, (0, 0), (width // 2, 0))
        assert 18 <= app.frame <= 21
        await drag(pilot, ScrubBar, (width // 2, 0), (width - 1, 0))
        assert app.frame == 39
        await drag(pilot, CurvePanel, (width // 2, 3), (0, 3))
        assert app.frame == 0
        assert not app.session.dirty


def cells_of(widget: Widget) -> list[list[tuple[str, object]]]:
    """Every character on a widget, with its style."""
    lines = (widget.render_line(y) for y in range(widget.size.height))
    return [[(c, segment.style) for segment in line for c in segment.text] for line in lines]


async def test_only_what_changes_is_drawn_again(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("c", "a", "enter")  # all curves: the most to draw
        await pilot.pause()
        for widget in (app.curves, app.bar):
            for step in (1, 1, 7, -3, 30, 0):
                before, old = cells_of(widget), app.frame
                app.action_step(step)
                touched = widget.touched(old, app.frame)
                assert sum(r.area for r in touched) <= widget.size.width + 2 * widget.size.height
                for y, line in enumerate(cells_of(widget)):
                    for x, cell in enumerate(line):
                        assert cell == before[y][x] or any(r.contains(x, y) for r in touched)


async def test_dragging_both_ends_and_leaving_the_bar(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        width = app.query_one(ScrubBar).size.width
        await drag(pilot, ScrubBar, (0, 1), (width // 8, 1), (width // 4, -9))
        start, end = app.session.kept(0)
        assert 9 <= start <= 11 and end == 40
        assert app.frame == start
        await drag(pilot, ScrubBar, (width - 1, 1), (width // 2, -5))
        start, end = app.session.kept(0)
        assert 19 <= end <= 22 and app.frame == end - 1
        # An end cannot pass the other, and one drag is one step to undo.
        await drag(pilot, ScrubBar, (app.query_one(ScrubBar).scale.column(end - 1), 1), (0, 1))
        assert app.session.kept(0) == (start, start + 2)
        await pilot.press("u")
        assert app.session.kept(0) == (start, end)
        await pilot.press("u", "u")
        assert not app.session.dirty


async def test_the_wheel_moves_one_frame(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot._post_mouse_events([_scroll_down()], ScrubBar, button=0)
        assert app.frame == 1


def _scroll_down() -> type:
    from textual.events import MouseScrollDown

    return MouseScrollDown


async def test_playing_stops_at_the_end_of_the_kept_part(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        app.session.apply(0, EpisodeEdit(start=5, end=15))
        await pilot.press("home")
        app.action_play()
        assert app.playing
        await until(lambda: not app.playing)
        assert app.frame == 14
        app.action_play()  # not by key: a slow machine could reach the end before the check
        assert app.playing and app.frame == 5


async def test_quitting_while_playing(dataset: Path) -> None:
    for _ in range(5):
        async with running(dataset) as (app, pilot):
            app.action_play()
            assert app.playing
            await pilot.pause(0.05)


@pytest.mark.parametrize("images", ["blocks", "kitty"])
async def test_pictures_are_shown(dataset: Path, images: ImageMode) -> None:
    async with running(dataset, images) as (app, _):
        await until(lambda: app.shown_frames > 0)
        assert not app.video._errors
        box = app.video.boxes["observation.images.front"]
        line = app.video.render_line(box.y + 1).text
        assert line.count("\U0010eeee" if images == "kitty" else "▀") >= box.columns


async def test_pictures_fill_the_panel_from_the_start(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await until(lambda: app.shown_frames > 0)
        await pilot.pause()
        boxes = app.video.boxes.values()
        assert max(box.y + box.rows for box in boxes) == app.video.size.height


async def test_pictures_are_shown_while_a_key_is_held(dataset: Path) -> None:
    """Each new episode comes before the pictures of the last one are ready."""
    async with running(dataset, "kitty") as (app, pilot):
        app._ask_terminal = app.on_cursor_position  # type: ignore[method-assign]
        app.on_cursor_position()  # a terminal that answers
        await until(lambda: app.shown_frames > 0)
        shown = app.shown_frames
        for n in range(40):
            app.show_episode(n % 4)
            await pilot.pause(0.02)
        assert app.shown_frames - shown >= 5
        app.show_episode(2)
        await until(lambda: app._sharp and not app._waiting)


async def test_moving_stops_the_sharp_pictures(dataset: Path) -> None:
    async with running(dataset, "kitty") as (app, pilot):
        app._pacer.ready = lambda _: False  # type: ignore[method-assign]
        await until(lambda: len(app._waiting) == 2)  # one for each camera
        assert all(part.is_sharp and len(part.encoded) == 1 for part in app._waiting)
        await pilot.press("right")
        assert not any(part.is_sharp for part in app._waiting)


async def test_the_terminal_says_when_it_has_read_everything(dataset: Path) -> None:
    async with running(dataset) as (app, _):
        assert app._pacer.round_trip is None
        app.post_message(CursorPosition(0, 0))
        await until(lambda: app._pacer.round_trip is not None)


@pytest.mark.parametrize(
    ("images", "tmux", "has_keyboard", "asked"),
    [
        ("kitty", False, True, ["\x1b[6n"] * 3),
        ("blocks", True, True, ["\x1b[6n"] * 3),  # tmux draws these itself, and answers itself
        # The answers could go to another pane later on, so only the first picture is timed:
        # there is one before it, and one after it.
        ("kitty", True, True, ["\x1bPtmux;\x1b\x1b[6n\x1b\\"] * 2),
        ("kitty", True, False, []),
    ],
)
async def test_who_is_asked_inside_tmux(
    dataset: Path,
    monkeypatch: pytest.MonkeyPatch,
    images: ImageMode,
    tmux: bool,
    has_keyboard: bool,
    asked: list[str],
) -> None:
    app = LazyLeRobot(Dataset.open(dataset), Terminal(images, tmux=tmux, has_keyboard=has_keyboard))
    written: list[str] = []
    async with app.run_test(size=(120, 40)):
        assert app._driver is not None
        monkeypatch.setattr(app._driver, "write", written.append)
        app._pacer = Pacer(asks=app.terminal.asks)
        app._measure()
        app.on_cursor_position()
        for _ in range(2):
            if app._pacer.asks == "once":
                app._ask_terminal()
                app.on_cursor_position()
            app._pacer.sent(time.monotonic(), 1000, 0)
            app._ask_terminal()
            app.on_cursor_position()
    assert [text for text in written if "[6n" in text] == asked


async def test_pictures_made_for_another_layout_are_not_shown(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await until(lambda: app.shown_frames > 0)
        frames = FrameSet(
            FrameRequest(0, 0, {}, {"observation.images.front": (4, 2)}),
            {"observation.images.front": np.zeros((4, 4, 3), dtype=np.uint8)},
            {},
        )
        app.video.show(app.video.paint(frames))
        await pilot.pause()
        box = app.video.boxes["observation.images.front"]
        assert "▀" * box.columns not in app.video.render_line(box.y + 1).text


async def test_a_broken_video_is_reported_in_its_place(dataset: Path) -> None:
    broken = dataset / "videos/observation.images.wrist/chunk-000/file-000.mp4"
    broken.write_bytes(b"no video")
    async with running(dataset) as (app, _):
        await until(lambda: app.shown_frames > 0)
        assert set(app.video._errors) == {"observation.images.wrist"}


async def test_marks_are_remembered_until_the_dataset_changes(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("d", "q")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        await pilot.press("y")
    async with running(dataset) as (app, _):
        assert app.edit.deleted
    info = dataset / "meta/info.json"
    info.write_text(info.read_text() + "\n")
    async with running(dataset) as (app, _):
        assert not app.session.dirty


async def test_choosing_curves_and_a_task(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        assert [c.label for c in app.chosen] == ["state/left_gripper", "state/right_gripper"]
        await pilot.press("c", "space", "enter")
        await pilot.pause()
        assert app.chosen[0].label == "state/shoulder"
        for expected in (len(app.dataset.channels), 0):  # all, then none
            await pilot.press("c", "a", "enter")
            await pilot.pause()
            assert len(app.chosen) == expected
        await pilot.press("t")
        await until(lambda: bool(app.screen.query(Input)))
        app.screen.query_one(Input).value = "fold the towel"
        await pilot.press("enter")
        await until(lambda: app.edit.task == "fold the towel")


async def test_flagging_and_coming_back(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "j", "e", "e")  # episodes 0, 2 and 3; the last one stays open
        assert app.episode == 3 and not app.session.dirty
        assert app.session.flagged() == [(0, "start"), (2, "end"), (3, "end")]
        assert str(app._episode_line(0)).startswith("   0   b ")
        assert "bad end" in str(app.status.render())
        await pilot.press("n")
        assert (app.episode, app.frame) == (3, 49)
        await pilot.press("n")  # around to the first
        assert (app.episode, app.frame) == (0, 0)
        await pilot.press("right", "right", "i", "n")
        assert (app.episode, app.frame) == (2, 29)
        await pilot.press("N")
        assert (app.episode, app.frame) == (3, 49)  # the flag of episode 0 is settled
        await pilot.press("e")
        assert app.episode == 3 and app.session.flagged() == [(2, "end")]
        await pilot.press("u", "u")
        assert app.episode == 0 and app.session.flags_of(0) == {"start"}


async def test_dragging_an_end_settles_its_flag(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "k", "e", "k")
        assert app.session.flags_of(0) == {"start", "end"}
        width = app.query_one(ScrubBar).size.width
        await drag(pilot, ScrubBar, (0, 1), (width // 4, 1))
        assert app.session.flags_of(0) == {"end"}
        await pilot.press("u")
        assert app.session.flags_of(0) == {"start", "end"} and not app.session.dirty


async def test_cutting_the_start_of_many_episodes(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("b", "j", "j", "b", "k", "greater_than_sign", "right", "right")
        assert (app.episode, app.frame) == (2, 12)
        await pilot.press("I")
        await until(lambda: bool(app.screen.query(Input)))
        field = app.screen.query_one(Input)
        assert field.value == "12"
        field.value = "none"
        await pilot.press("enter")
        assert app.screen.query(Input)  # it is asked again
        field.value = "8"
        await pilot.press("enter")
        await until(lambda: app.session.dirty)
        assert app.session.edits == {0: EpisodeEdit(start=8), 3: EpisodeEdit(start=8)}
        assert not app.session.flags
        await pilot.press("u")
        assert len(app.session.flagged()) == 2


async def test_the_help_fits_into_its_box(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("question_mark")
        await pilot.pause()
        text = app.screen.query_one(Static)
        assert text.size.height == len(HELP.splitlines())  # no line had to be broken


async def test_without_lerobot_saving_says_what_to_install(
    dataset: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backend, "is_available", lambda: False)
    async with running(dataset) as (app, pilot):
        await pilot.press("d", "ctrl+s")
        await until(lambda: isinstance(app.screen, MessageDialog))
        assert "lazylerobot[lerobot]" in str(app.screen.query_one(Static).render())


@pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")
async def test_saving_in_place(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("shift+right", "i", "down", "d", "ctrl+s")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        await pilot.press("y")
        await until(lambda: isinstance(app.screen, MessageDialog), 60)
        assert not app.session.dirty
        assert [e.length for e in app.dataset.episodes] == [30, 30, 50]
    assert len(list((dataset.parent / "_backup").iterdir())) == 1


@pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")
async def test_flags_follow_their_episodes_when_saving(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("d", "j", "j", "e", "ctrl+s")
        await until(lambda: isinstance(app.screen, ConfirmDialog))
        text = str(app.screen.query_one(Static).render())
        assert "1 episode is still flagged" in text
        await pilot.press("y")
        await until(lambda: isinstance(app.screen, MessageDialog), 60)
        assert app.session.flagged() == [(1, "end")] and not app.session.dirty
        assert "e " in str(app._episode_line(1))[7:10]


@pytest.mark.skipif(not backend.is_available(), reason="needs LeRobot")
async def test_a_failed_save_keeps_the_marks(dataset: Path) -> None:
    async with running(dataset) as (app, pilot):
        await pilot.press("d", "w")
        await until(lambda: bool(app.screen.query(Input)))
        app.screen.query_one(Input).value = str(dataset)
        await pilot.press("enter")
        await until(lambda: isinstance(app.screen, MessageDialog), 60)
        assert app.edit.deleted
    assert saving.Dataset.open(dataset).total_frames == 180
