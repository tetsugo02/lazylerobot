"""Encode a video file again."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import av
from av.video.frame import PictureType


def encode_again(arguments: tuple[Path, Any, int | None]) -> Path:
    """Replace a video by one made with other settings (a LeRobot ``VideoEncoderConfig``).

    LeRobot has a function for this, but as of 0.7.1 it hands decoded frames on with their
    old picture type. The encoder then keeps the old keyframes, whatever interval is asked for.
    """
    path, encoder, threads = arguments
    temporary = path.with_name(path.name + ".encoding.mp4")
    options = encoder.get_codec_options(threads, as_strings=True)
    with (
        av.open(str(path)) as source,
        av.open(str(temporary), "w", options={"movflags": "faststart"}) as target,
    ):
        old = source.streams.video[0]
        new = target.add_stream(encoder.vcodec, old.base_rate, options=options)
        codec = new.codec_context
        codec.width, codec.height = old.codec_context.width, old.codec_context.height
        codec.pix_fmt = encoder.pix_fmt
        for frame in source.decode(old):
            picture = frame.reformat(format=encoder.pix_fmt)
            picture.pict_type = PictureType.NONE
            target.mux(new.encode(picture))
        target.mux(new.encode())
    temporary.replace(path)
    return path


def signature(path: Path) -> tuple[object, ...]:
    """Files with the same signature can be joined without encoding them again."""
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        codec = stream.codec_context
        found = (
            codec.codec.name,
            codec.width,
            codec.height,
            codec.pix_fmt,
            stream.time_base,
            stream.base_rate,
            bytes(codec.extradata or b""),
        )
    return found
