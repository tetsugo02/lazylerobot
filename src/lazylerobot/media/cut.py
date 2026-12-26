"""Take frames out of a video file, and encode as little as possible again.

Most frames of a video only say how they differ from others; those they need go back to a
keyframe. So what lies between two keyframes can be copied as it is, and only where a part
begins or ends in between, those few frames have to be encoded again.
"""

from __future__ import annotations

import io
import zlib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from pathlib import Path
from typing import IO, Any

import av
import numpy as np
from av.video.frame import PictureType

Range = tuple[int, int]
"""Frames from the first up to, but not including, the second."""


class CannotCut(Exception):
    """The file is not built the way this module relies on."""


@dataclass(frozen=True)
class Packets:
    """The frames of a file as they are stored, in the order in which they are decoded."""

    numbers: tuple[int, ...]
    """Which frame of the video each one is."""
    keys: tuple[bool, ...]
    checksums: tuple[int, ...]
    delay: int = 0
    """How many frames earlier than shown the first one is decoded."""

    def __len__(self) -> int:
        return len(self.numbers)

    @cached_property
    def cuts(self) -> list[int]:
        """Where the file can be cut without encoding: at keyframes with everything that is
        shown before them in front, and everything that is shown after them behind."""
        count = len(self)
        before = np.maximum.accumulate([-1, *self.numbers])
        after = np.minimum.accumulate([count, *self.numbers[::-1]])[::-1]
        clean = [
            at
            for at in range(count)
            if self.keys[at] and before[at] < self.numbers[at] == after[at]
        ]
        return [*clean, count]

    @cached_property
    def _positions(self) -> list[int]:
        positions = [0] * len(self)
        for at, number in enumerate(self.numbers):
            positions[number] = at
        return positions

    def needed(self, frame: int) -> tuple[int, ...]:
        """The checksums of all that is decoded to show a frame. If they are the same in two
        files with the same settings, so is the picture."""
        end = start = self._positions[frame]
        while start > 0 and not (self.keys[start] and self.numbers[start] <= frame):
            start -= 1
        return self.checksums[start : end + 1]


def count_frames(path: Path) -> int:
    """How many frames a file has, as its header says."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        count = stream.frames or sum(1 for packet in container.demux(stream) if packet.size)
    return count


def read_packets(path: Path, fps: float) -> Packets:
    numbers: list[int] = []
    keys: list[bool] = []
    checksums: list[int] = []
    delay = 0
    with av.open(str(path)) as container:
        if len(container.streams) != 1 or not container.streams.video:
            raise CannotCut(f"{path.name} has more than a video in it")
        for packet in container.demux(container.streams.video[0]):
            if not packet.size:
                continue
            if packet.pts is None or packet.time_base is None:
                raise CannotCut(f"{path.name} has frames without a time")
            number = float(packet.pts * packet.time_base) * fps
            if abs(number - round(number)) > 0.1:
                raise CannotCut(f"the frames of {path.name} do not come at {fps:g} fps")
            if not numbers and packet.dts is not None:
                delay = round(float((packet.pts - packet.dts) * packet.time_base) * fps)
            numbers.append(round(number))
            keys.append(packet.is_keyframe)
            checksums.append(zlib.crc32(packet))
    if sorted(numbers) != list(range(len(numbers))):
        raise CannotCut(f"{path.name} has gaps between its frames")
    return Packets(tuple(numbers), tuple(keys), tuple(checksums), delay)


@dataclass(frozen=True)
class _Piece:
    """A run of frames in the new file: packets to copy, or frames to encode again."""

    copy: bool
    begin: int
    end: int


def _plan(packets: Packets, ranges: Sequence[Range]) -> list[_Piece]:
    pieces = []
    for begin, end in ranges:
        cut = next(at for at in packets.cuts if at >= begin)
        if cut >= end:
            pieces.append(_Piece(False, begin, end))
            continue
        if cut > begin:
            pieces.append(_Piece(False, begin, cut))
        last = max(at for at in packets.cuts if at <= end)
        if last > cut:
            pieces.append(_Piece(True, cut, last))
        if last < end:
            # The frames up to the end may need one that is shown later.
            whole = max(packets.numbers[last:end]) < end
            pieces.append(_Piece(whole, last, end))
    return pieces


def join(ranges: Sequence[Range]) -> list[Range]:
    """The same frames in as few ranges as possible, in order."""
    joined: list[Range] = []
    for begin, end in sorted(ranges):
        if joined and begin <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((begin, end))
    return joined


def keep_frames(path: Path, target: Path, ranges: Sequence[Range], fps: float, encoder: Any) -> int:
    """Write ``target`` with the given frames of ``path`` only, without gaps between them.

    ``ranges`` have to be as ``join`` returns them. ``encoder`` is a LeRobot
    ``VideoEncoderConfig`` with the settings of the file. Returns how many frames were
    encoded again.
    """
    packets = read_packets(path, fps)
    if not ranges or ranges[0][0] < 0 or ranges[-1][1] > len(packets):
        raise CannotCut(f"{path.name} has {len(packets)} frames, not those that are asked for")
    pieces = _plan(packets, ranges)
    try:
        made = {p: _encode(path, (p.begin, p.end), fps, encoder) for p in pieces if not p.copy}
        with av.open(str(path)) as container:
            header = _header(container)
        if all(part.header == header for part in made.values()):
            _splice(path, target, packets, pieces, made, fps)
            return sum(p.end - p.begin for p in made)
        # Encoded with settings that are not known. Frames cannot be added to it.
        _write_encoded(path, str(target), ranges, fps, encoder)
        return sum(end - begin for begin, end in ranges)
    except (av.FFmpegError, ValueError, LookupError) as error:
        raise CannotCut(f"{path.name}: {error}") from error


def _header(container: Any) -> bytes:
    return bytes(container.streams.video[0].codec_context.extradata or b"")


@dataclass(frozen=True)
class _Encoded:
    header: bytes
    packets: list[tuple[int, bytes, bool]]
    """For each, in the order of decoding: the number of its frame, itself, and whether it is
    a keyframe."""


def _frames(path: Path, ranges: Sequence[Range], fps: float) -> Iterator[av.VideoFrame]:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        for begin, end in ranges:
            assert stream.time_base is not None
            container.seek(_ticks(begin, fps, stream.time_base), stream=stream)
            expected = begin
            for frame in container.decode(stream):
                if frame.time is None or round(frame.time * fps) < begin:
                    continue
                if round(frame.time * fps) != expected:
                    raise LookupError(f"frame {expected} cannot be decoded")
                yield frame
                expected += 1
                if expected == end:
                    break
            if expected != end:
                raise LookupError(f"frame {expected} cannot be decoded")


def _ticks(frame: int, fps: float, base: Fraction) -> int:
    return round(frame / Fraction(fps).limit_denominator(100_000) / base)


def _write_encoded(
    path: Path, target: str | IO[bytes], ranges: Sequence[Range], fps: float, encoder: Any
) -> None:
    rate = Fraction(fps).limit_denominator(100_000)
    # To put the index in front, the file is read again. That only works with one on disk.
    options = {"movflags": "faststart"} if isinstance(target, str) else {}
    with av.open(target, "w", format="mp4", options=options) as output:
        stream: Any = None
        for number, frame in enumerate(_frames(path, ranges, fps)):
            if stream is None:
                settings = encoder.get_codec_options(as_strings=True)
                stream = output.add_stream(encoder.vcodec, rate=rate, options=settings)
                stream.width, stream.height = frame.width, frame.height
                stream.pix_fmt = encoder.pix_fmt
            picture = frame.reformat(format=encoder.pix_fmt)
            # Left as it is, the encoder would keep the old keyframes.
            picture.pict_type = PictureType.NONE
            picture.pts, picture.time_base = number, 1 / rate
            output.mux(stream.encode(picture))
        output.mux(stream.encode())


def _encode(path: Path, part: Range, fps: float, encoder: Any) -> _Encoded:
    memory = io.BytesIO()
    _write_encoded(path, memory, [part], fps, encoder)
    memory.seek(0)
    with av.open(memory, "r") as container:
        packets = [
            (round(float(packet.pts * packet.time_base) * fps), bytes(packet), packet.is_keyframe)
            for packet in container.demux(container.streams.video[0])
            if packet.size and packet.pts is not None and packet.time_base is not None
        ]
        header = _header(container)
    if sorted(number for number, *_ in packets) != list(range(part[1] - part[0])):
        raise LookupError("the encoder has left out frames")
    return _Encoded(header, packets)


def _splice(
    path: Path,
    target: Path,
    packets: Packets,
    pieces: Sequence[_Piece],
    made: dict[_Piece, _Encoded],
    fps: float,
) -> None:
    numbers: list[int] = []
    for piece in pieces:
        own = (
            [number - piece.begin for number in packets.numbers[piece.begin : piece.end]]
            if piece.copy
            else [number for number, *_ in made[piece].packets]
        )
        first = len(numbers)
        numbers += [first + number for number in own]
    # Frames that others need have to be decoded before they are shown. It is not less than in
    # the old file: otherwise this one could not be joined with others of the dataset.
    delay = max(packets.delay, *(at - number for at, number in enumerate(numbers)))

    with av.open(str(path)) as source:
        old = source.streams.video[0]
        base = old.time_base
        assert base is not None
        options = {"movflags": "faststart"}
        with av.open(str(target), "w", format="mp4", options=options) as output:
            new = output.add_stream_from_template(old, opaque=True)
            new.time_base = base
            for at, (data, key) in enumerate(_contents(source, pieces, made)):
                packet = av.Packet(data)
                packet.stream, packet.time_base, packet.is_keyframe = new, base, key
                packet.pts = _ticks(numbers[at], fps, base)
                packet.dts = _ticks(at - delay, fps, base)
                # Without it, players leave out the last frame.
                packet.duration = _ticks(1, fps, base)
                output.mux(packet)


def _contents(
    source: Any, pieces: Sequence[_Piece], made: dict[_Piece, _Encoded]
) -> Iterator[tuple[bytes, bool]]:
    """The packets of the new file, reading the old one through once."""
    stored = (packet for packet in source.demux(source.streams.video[0]) if packet.size)
    at = 0
    for piece in pieces:
        if not piece.copy:
            yield from ((data, key) for _, data, key in made[piece].packets)
            continue
        while at < piece.end:
            packet = next(stored)
            if at >= piece.begin:
                yield bytes(packet), packet.is_keyframe
            at += 1
