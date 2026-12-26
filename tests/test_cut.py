"""Taking frames out of video files."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from lazylerobot.media import cut

FPS = 30
LENGTH = 90


@dataclass(frozen=True)
class Settings:
    """What is needed of a LeRobot VideoEncoderConfig."""

    vcodec: str
    g: int
    extra: tuple[tuple[str, str], ...] = ()
    pix_fmt: str = "yuv420p"

    def get_codec_options(self, *_: object, **__: object) -> dict[str, str]:
        return {"g": str(self.g), "crf": "20", **dict(self.extra)}


SETTINGS = {
    "h264": Settings("libx264", 2),
    "h264-rare-keyframes": Settings("libx264", 250),
    "h264-open": Settings("libx264", 12, (("x264-params", "open-gop=1:bframes=3"),)),
    "av1": Settings("libsvtav1", 2, (("preset", "12"),)),
    "av1-rare-keyframes": Settings("libsvtav1", 60, (("preset", "12"),)),
}


def write(path: Path, settings: Settings) -> None:
    y, x = np.mgrid[0:96, 0:128]
    with av.open(str(path), "w") as output:
        stream: Any = output.add_stream(
            settings.vcodec, rate=FPS, options=settings.get_codec_options()
        )
        stream.width, stream.height, stream.pix_fmt = 128, 96, settings.pix_fmt
        for n in range(LENGTH):
            picture = np.stack([(x + 3 * n) % 256, (y * 2 + n) % 256, x * 0 + 40], 2)
            picture[:12, : n + 8] = 255  # tells which frame this is
            output.mux(stream.encode(av.VideoFrame.from_ndarray(picture.astype(np.uint8), "rgb24")))
        output.mux(stream.encode())


def read(path: Path) -> list[np.ndarray[Any, Any]]:
    with av.open(str(path)) as container:
        return [frame.to_ndarray(format="gray").astype(int) for frame in container.decode(video=0)]


@pytest.fixture(scope="module", params=SETTINGS.values(), ids=SETTINGS.keys())
def video(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, Settings]:
    path = tmp_path_factory.mktemp("video") / "old.mp4"
    write(path, request.param)
    return path, request.param


@pytest.mark.parametrize(
    "ranges",
    [
        [(0, 90)],
        [(7, 90)],
        [(0, 51)],
        [(3, 4), (5, 6), (31, 32), (89, 90)],
        [(11, 41), (60, 77)],
        [(12, 24), (61, 63)],
    ],
    ids=str,
)
def test_only_the_given_frames_are_left(
    video: tuple[Path, Settings], tmp_path: Path, ranges: list[tuple[int, int]]
) -> None:
    path, settings = video
    before = path.read_bytes()
    target = tmp_path / "new.mp4"
    encoded = cut.keep_frames(path, target, ranges, FPS, settings)
    assert path.read_bytes() == before
    old, new = read(path), read(target)
    wanted = [n for begin, end in ranges for n in range(begin, end)]
    assert len(new) == len(wanted) == cut.count_frames(target)

    assert cut.read_packets(target, FPS).delay == cut.read_packets(path, FPS).delay

    source, result = cut.read_packets(path, FPS), cut.read_packets(target, FPS)
    exact = [source.needed(n) == result.needed(at) for at, n in enumerate(wanted)]
    assert len(wanted) - sum(exact) <= encoded
    for at, n in enumerate(wanted):
        if exact[at]:
            np.testing.assert_array_equal(new[at], old[n])
        else:
            assert np.abs(new[at] - old[n]).mean() < 6
        assert abs(int((new[at][3] > 200).sum()) - int((old[n][3] > 200).sum())) <= 2
    if settings.g == 2:
        assert encoded <= 2 * len(ranges)
        assert sum(exact) == len(wanted) - encoded


def test_a_file_with_unknown_settings_is_encoded_as_a_whole(tmp_path: Path) -> None:
    write(tmp_path / "old.mp4", SETTINGS["h264"])
    other = Settings("libx264", 2, (("preset", "ultrafast"),))
    encoded = cut.keep_frames(tmp_path / "old.mp4", tmp_path / "new.mp4", [(7, 40)], FPS, other)
    old, new = read(tmp_path / "old.mp4"), read(tmp_path / "new.mp4")
    assert encoded == len(new) == 33
    assert all(np.abs(new[n] - old[n + 7]).mean() < 6 for n in range(33))


def test_what_cannot_be_cut(tmp_path: Path) -> None:
    path = tmp_path / "old.mp4"
    write(path, SETTINGS["h264"])
    with pytest.raises(cut.CannotCut, match="do not come at 25 fps"):
        cut.keep_frames(path, tmp_path / "new.mp4", [(1, 5)], 25, SETTINGS["h264"])
    with pytest.raises(cut.CannotCut, match="90 frames"):
        cut.keep_frames(path, tmp_path / "new.mp4", [(1, 95)], FPS, SETTINGS["h264"])
    with pytest.raises(cut.CannotCut):
        cut.keep_frames(path, tmp_path / "new.mp4", [(1, 5)], FPS, Settings("nothing", 2))


def test_ranges_are_joined() -> None:
    assert cut.join([(5, 9), (0, 3), (3, 5), (12, 14), (13, 20)]) == [(0, 9), (12, 20)]
