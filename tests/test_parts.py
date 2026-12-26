"""The parts that decide things without a screen."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from PIL import Image

from lazylerobot.dataset.reader import Dataset, DatasetError, Episode
from lazylerobot.media import kitty
from lazylerobot.media.decoder import ImageSource, VideoSource
from lazylerobot.media.kitty import Colours, Transfer
from lazylerobot.media.pacing import Pacer
from lazylerobot.media.terminal import interpret
from lazylerobot.tui.timeline import Scale
from lazylerobot.tui.video import arrange, half_blocks

GHOSTTY = b"\x1b_Gi=31;OK\x1b\\\x1bP>|ghostty 1.3.0\x1b\\\x1b[6;34;16t\x1b[?62;22c"


def test_what_a_terminal_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TERM", "xterm-256color")
    remote = interpret(GHOSTTY, "auto", remote=True)
    assert (remote.images, remote.transfer, remote.cell) == ("kitty", Transfer.DIRECT, (16, 34))
    local = interpret(b"\x1b_Gi=32;OK\x1b\\" + GHOSTTY, "auto", remote=False)
    assert local.transfer is Transfer.FILE
    assert interpret(GHOSTTY, "blocks", remote=False).images == "blocks"
    # WezTerm has the protocol but not the placeholders.
    assert interpret(GHOSTTY.replace(b"ghostty", b"WezTerm"), "auto", False).images == "blocks"
    assert interpret(b"", "auto", remote=False).images == "blocks"


@pytest.mark.parametrize(("frames", "columns"), [(902, 100), (30, 100), (2, 40), (1, 10)])
def test_every_column_and_both_ends_can_be_reached(frames: int, columns: int) -> None:
    scale = Scale(frames, columns)
    assert (scale.frame(-50), scale.frame(0.2)) == (0, 0)
    assert scale.frame(columns - 0.5) == scale.frame(columns + 50) == frames - 1
    for column in range(1, columns - 1):
        assert abs(scale.column(scale.frame(column + 0.5)) - column) <= max(1, columns / frames)


SIZES = (390_000, 160_000, 100_000, 60_000)


def over_a_link(pacer: Pacer, rate: float, there_and_back: float, seconds: float = 12) -> int:
    """How many pictures arrive when there is always one to send."""
    now, free, arrivals, shown = 0.0, 0.0, list[float](), 0
    while now < seconds:
        while arrivals and arrivals[0] <= now:
            pacer.answered(arrivals.pop(0))
            shown += 1
        if pacer.ready(now):
            size = SIZES[pacer.level]
            pacer.sent(now, size, pacer.level)
            free = max(now, free) + size / rate
            arrivals.append(free + there_and_back)
        now += 0.002
    return shown


@pytest.mark.parametrize("remote", [False, True])
@pytest.mark.parametrize(
    ("megabits", "level", "pictures"),
    [(100, 0, 25), (35, 1, 20), (18, 2, 18), (5, 3, 9), (1, 3, 0.8)],
)
def test_moving_pictures_adapt_to_the_link(
    megabits: float, level: int, pictures: float, remote: bool
) -> None:
    for there_and_back in (0.005, 0.05, 0.2):
        pacer = Pacer(remote, round_trip=there_and_back)
        shown = over_a_link(pacer, megabits * 1e6 / 8, there_and_back)
        assert pacer.level == level
        assert shown / 12 >= pictures * 0.8


def test_pictures_do_not_pile_up_on_the_way() -> None:
    pacer = Pacer(round_trip=0.05)
    pacer.sent(0.0, 100_000, 3)
    assert not pacer.ready(0.1)  # nothing is known yet: one at a time
    pacer.answered(0.15)  # 0.1 s of sending: a megabyte in a second
    pacer.sent(0.15, 100_000, 3)
    assert not pacer.ready(0.15) and pacer.ready(0.24)  # the first one is still under way
    wait = pacer.wait(0.15)
    assert wait is not None and pacer.ready(0.15 + wait + 0.001)


def test_a_late_answer_is_taken_as_one() -> None:
    pacer = Pacer()
    pacer.sent(0.0, 1000)
    assert pacer.ready(1.1)  # given up
    pacer.sent(1.1, 1000)
    pacer.answered(1.2)
    pacer.sent(1.3, 1000)
    pacer.answered(1.35)
    assert pacer.rate is not None and pacer.ready(1.36)


def test_a_terminal_that_never_answers_still_gets_pictures() -> None:
    pacer = Pacer()
    pacer.sent(0.0, 1000)
    assert not pacer.ready(0.5)
    assert pacer.ready(1.1)
    pacer.sent(1.1, 1000)
    assert pacer.ready(1.25)


@pytest.mark.parametrize("count", [1, 2, 3, 5, 8])
def test_pictures_do_not_overlap(count: int) -> None:
    cameras = [(str(n), (640, 480) if n % 2 else (240, 320)) for n in range(count)]
    boxes = arrange(cameras, (120, 30), (10, 20))
    assert len(boxes) == count
    taken: set[tuple[int, int]] = set()
    for box in boxes:
        cells = {(x, y) for x in range(box.x, box.x + box.columns)
                 for y in range(box.y - 1, box.y + box.rows)}  # fmt: skip
        assert not cells & taken
        assert all(0 <= x < 120 and 0 <= y < 30 for x, y in cells)
        taken |= cells


@pytest.mark.parametrize(
    ("colours", "tolerance"), [(Colours.EXACT, 0), (Colours.FINE, 2), (Colours.PALETTE, 40)]
)
def test_a_sent_picture_is_whole(colours: Colours, tolerance: int) -> None:
    x, y = np.meshgrid(np.arange(160), np.arange(120))
    picture = np.stack([x, y * 2, x // 2 + y], axis=2).astype(np.uint8)
    codes = kitty.show(7, kitty.encode(picture, Transfer.DIRECT, colours), 20, 10)
    parts = re.findall(r"\x1b_G([^;]*);([^\x1b]*)\x1b\\", codes)
    assert all(len(payload) <= kitty.CHUNK for _, payload in parts)
    assert parts[0][0].endswith("m=1") == (len(parts) > 1)
    data = base64.b64decode("".join(payload for _, payload in parts))
    received = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype(int)
    assert np.abs(received - picture).max() <= tolerance


def test_frames_are_the_same_in_any_order(original: Path) -> None:
    dataset = Dataset.open(original)
    video = dataset.episodes[1].videos["observation.images.front"]
    straight = VideoSource(video, dataset.fps)
    frames = [straight.read(i, (320, 240)) for i in range(60)]
    # The green bar at the top grows with the frame number: it tells which frame this is.
    for number in (0, 20, 59):
        green = frames[number][3, :, 1].astype(int) - frames[number][3, :, 0]
        assert abs(int((green > 60).sum()) - 320 * (number + 1) / 60) <= 3
    jumping = VideoSource(video, dataset.fps)
    for number in (59, 0, 31, 30, 32, 5, 58):
        np.testing.assert_array_equal(jumping.read(number, (320, 240)), frames[number])


def test_other_directories_are_refused(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="not a LeRobot dataset"):
        Dataset.open(tmp_path)
    (tmp_path / "meta").mkdir()
    (tmp_path / "meta/info.json").write_text('{"codebase_version": "v2.1", "features": {}}')
    with pytest.raises(DatasetError, match=r"only v3\.0"):
        Dataset.open(tmp_path)


def test_blocks_of_one_colour_are_sent_together() -> None:
    picture = np.zeros((4, 6, 3), dtype=np.uint8)
    picture[0, 3:] = (200, 100, 50)
    first, second = half_blocks(picture)
    assert [segment.text for segment in first] == ["▀▀▀", "▀▀▀"]
    assert [segment.text for segment in second] == ["▀" * 6]
    assert first[0].style != first[1].style
    picture[0, 3:] += 9  # a little noise
    assert len(half_blocks(picture, Colours.PALETTE)[0]) == 2


def test_stored_pictures_are_read_in_the_order_of_their_frames(tmp_path: Path) -> None:
    colours = [10, 20, 30, 40]
    cells = []
    for number, colour in enumerate(colours):
        data = io.BytesIO()
        Image.new("RGB", (8, 6), (colour, 0, 0)).save(data, "PNG")
        (tmp_path / f"{number}.png").write_bytes(data.getvalue())
        # LeRobot puts them into the table, or only says where they are.
        cells.append({"bytes": None if number == 2 else data.getvalue(), "path": f"{number}.png"})
    order = [2, 0, 3, 1]
    table = pa.table(
        {"top": [cells[n] for n in order], "frame_index": order, "episode_index": [0] * 4}
    )
    pq.write_table(table, tmp_path / "data.parquet")
    episode = Episode(0, 4, "", tmp_path / "data.parquet", {})
    source = ImageSource(Dataset(tmp_path, {"fps": 30}, {}, [episode], [], {}), episode, "top")
    assert [int(source.read(n, (8, 6))[0, 0, 0]) for n in range(4)] == colours
