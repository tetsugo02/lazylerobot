"""Decode frames in the background, always for the latest request."""

from __future__ import annotations

import io
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Protocol

import av
import numpy as np
import numpy.typing as npt
from PIL import Image

from lazylerobot.dataset.reader import Dataset, Episode, VideoSlice
from lazylerobot.media.kitty import Colours

RGB = npt.NDArray[np.uint8]
Size = tuple[int, int]
"""Width and height in pixels."""


class FrameSource(Protocol):
    def read(self, frame: int, size: Size) -> RGB: ...

    def close(self) -> None: ...


class VideoSource:
    """Frames of one episode's part of a video file."""

    AHEAD = 1.0
    """Seconds up to which decoding on is cheaper than seeking."""

    def __init__(self, video: VideoSlice, fps: float) -> None:
        self._video, self._fps = video, fps
        self._container = av.open(str(video.path))
        self._stream = self._container.streams.video[0]
        # Decoding several frames at once would hold back the first one until all are begun,
        # and here it is mostly the first one that is waited for.
        self._stream.codec_context.thread_type = "SLICE"
        self._frames: Iterator[av.VideoFrame] = iter(())
        self._last: av.VideoFrame | None = None

    def read(self, frame: int, size: Size) -> RGB:
        wanted = self._video.start + frame / self._fps
        picture = self._find(wanted)
        if picture is None:
            raise LookupError(f"no frame at {wanted:.3f}s in {self._video.path.name}")
        width, height = size
        return np.asarray(
            picture.reformat(width, height, format="rgb24").to_ndarray(), dtype=np.uint8
        )

    def _find(self, wanted: float) -> av.VideoFrame | None:
        half = 0.5 / self._fps
        last = self._last
        if last is not None and last.time is not None:
            if abs(last.time - wanted) < half:
                return last
            if not last.time < wanted < last.time + self.AHEAD:
                last = None
        if last is None or last.time is None:
            base = self._stream.time_base
            assert base is not None
            self._container.seek(max(0, int((wanted - half) / base)), stream=self._stream)
            self._frames = self._container.decode(self._stream)
        for picture in self._frames:
            self._last = picture
            if picture.time is not None and picture.time > wanted - half:
                break
        return self._last

    def close(self) -> None:
        self._container.close()


class ImageSource:
    """Frames of a camera stored as pictures in the data files."""

    def __init__(self, dataset: Dataset, episode: Episode, key: str) -> None:
        self._pictures = dataset.read_encoded_images(episode, key)

    def read(self, frame: int, size: Size) -> RGB:
        with Image.open(io.BytesIO(self._pictures.read(frame))) as picture:
            return np.asarray(picture.convert("RGB").resize(size), dtype=np.uint8)

    def close(self) -> None:
        pass


@dataclass(frozen=True)
class FrameRequest:
    episode: int
    frame: int
    sizes: Mapping[str, Size]
    """The size to decode to, for each camera."""
    cells: Mapping[str, Size]
    """The columns and rows each picture will cover."""
    colours: Colours = Colours.EXACT
    level: int | None = None
    """Which of the qualities for moving pictures this is; None for full quality."""


@dataclass(frozen=True)
class FrameSet:
    request: FrameRequest
    pictures: Mapping[str, RGB]
    errors: Mapping[str, str]


class Decoder:
    """One thread that decodes the newest request and drops those it had no time for."""

    def __init__(self, dataset: Dataset, deliver: Callable[[FrameSet], None]) -> None:
        self._dataset, self._deliver = dataset, deliver
        self._sources: dict[str, FrameSource] = {}
        self._episode = -1
        self._next: FrameRequest | None = None
        self._stopped = False
        self._wake = threading.Condition()
        self._thread = threading.Thread(target=self._run, name="decoder", daemon=True)
        self._thread.start()

    def request(self, request: FrameRequest) -> None:
        with self._wake:
            self._next = request
            self._wake.notify()

    def stop(self) -> None:
        with self._wake:
            self._stopped = True
            self._wake.notify()

    def _run(self) -> None:
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._stopped or self._next is not None)
                if self._stopped:
                    break
                request, self._next = self._next, None
            if request is not None:
                self._deliver(self._decode(request))
        self._close()

    def _close(self) -> None:
        for source in self._sources.values():
            source.close()
        self._sources = {}

    def _decode(self, request: FrameRequest) -> FrameSet:
        if request.episode != self._episode:
            self._close()
            self._episode = request.episode
        pictures: dict[str, RGB] = {}
        errors: dict[str, str] = {}
        for key, size in request.sizes.items():
            try:
                if key not in self._sources:
                    self._sources[key] = self._open(request.episode, key)
                pictures[key] = self._sources[key].read(request.frame, size)
            except Exception as error:  # a broken video must not stop the others
                errors[key] = str(error) or type(error).__name__
        return FrameSet(request, pictures, errors)

    def _open(self, index: int, key: str) -> FrameSource:
        episode = self._dataset.episodes[index]
        if key in episode.videos:
            return VideoSource(episode.videos[key], self._dataset.fps)
        return ImageSource(self._dataset, episode, key)
