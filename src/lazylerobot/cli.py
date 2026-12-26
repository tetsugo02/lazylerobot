"""The command line."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from lazylerobot import __version__

if TYPE_CHECKING:
    from lazylerobot.dataset.reader import Dataset
    from lazylerobot.media.terminal import Terminal

TRUE_COLOUR = ("ghostty", "kitty", "wezterm", "iterm", "foot", "alacritty")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lazylerobot", description="View and edit a LeRobot v3.0 dataset in the terminal."
    )
    parser.add_argument(
        "dataset",
        nargs="?",
        type=Path,
        help="the directory that holds meta/; without it, choose one in the program",
    )
    parser.add_argument("--demo", action="store_true", help="open a small synthetic dataset")
    parser.add_argument(
        "--images",
        choices=("auto", "kitty", "blocks"),
        default="auto",
        help="how to draw pictures: sharp (kitty: Ghostty, Kitty) or as coloured blocks",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _parser()
    options = parser.parse_args(arguments)
    if options.demo and options.dataset is not None:
        parser.error("name a dataset or use --demo, not both")
    if options.demo:
        with tempfile.TemporaryDirectory(prefix="lazylerobot-") as folder:
            from lazylerobot import demo

            print("Making a synthetic dataset ...")
            return _run(demo.create(Path(folder) / "demo"), options.images)
    return _run(options.dataset, options.images)


def _run(root: Path | None, images: str) -> int:
    from lazylerobot.dataset.reader import Dataset, DatasetError
    from lazylerobot.media.terminal import detect

    try:
        dataset = None if root is None else Dataset.open(root)
    except (DatasetError, OSError) as error:
        print(f"lazylerobot: {error}", file=sys.stderr)
        return 1
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("lazylerobot: needs a terminal", file=sys.stderr)
        return 1
    terminal = detect("auto" if images == "auto" else "kitty" if images == "kitty" else "blocks")
    if terminal.images == "kitty" or any(name in terminal.name for name in TRUE_COLOUR):
        # SSH does not pass COLORTERM on. Without it colours would be rounded, and colours
        # are what names the pictures. Textual reads it when it is imported.
        os.environ["COLORTERM"] = "truecolor"
    return _choose(terminal) if dataset is None else _show(dataset, terminal)[0]


def _choose(terminal: Terminal) -> int:
    """Let the user choose a dataset, and then another one, until they have seen enough."""
    from lazylerobot.dataset.places import ThisComputer
    from lazylerobot.tui.start import ChooseDataset

    place = ThisComputer()
    folder = place.here()
    while True:
        start = ChooseDataset(place, folder)
        dataset = start.run()
        if dataset is None:
            return start.return_code or 0
        code, last = _show(dataset, terminal, can_go_back=True)
        if last is None:
            return code
        # Links stay as the user knows them, unless what was saved is somewhere else.
        folder = start.here if last == dataset.root else PurePosixPath(last.parent)


def _show(
    dataset: Dataset, terminal: Terminal, can_go_back: bool = False
) -> tuple[int, Path | None]:
    """Show a dataset. If the user goes back then, also says which one was open in the end."""
    from lazylerobot.media.kitty import remove_unread_files
    from lazylerobot.tui.app import LazyLeRobot

    app = LazyLeRobot(dataset, terminal, can_go_back)
    app.run()
    remove_unread_files()
    sys.stdout.write(app.forget_pictures)
    sys.stdout.flush()
    return app.return_code or 0, app.dataset.root if app.went_back else None
