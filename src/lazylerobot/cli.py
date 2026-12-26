"""The command line."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from lazylerobot import __version__

if TYPE_CHECKING:
    from lazylerobot.dataset.places import Place
    from lazylerobot.dataset.reader import Dataset
    from lazylerobot.media.terminal import Terminal

TRUE_COLOUR = ("ghostty", "kitty", "wezterm", "iterm", "foot", "alacritty")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lazylerobot",
        description="Clean up LeRobot datasets (v3.0) in the terminal: "
        "watch, trim and delete bad episodes, even over SSH.",
    )
    parser.add_argument(
        "dataset",
        nargs="?",
        help="the directory that holds meta/, on another computer as HOST:PATH; "
        "without it, choose one in the program",
    )
    parser.add_argument(
        "--repo-id",
        metavar="NAME",
        help="open a dataset by its name on the Hugging Face Hub, such as lerobot/pusht; only what "
        "you look at is fetched. One of that name that was recorded here comes first",
    )
    parser.add_argument("--repo_id", dest="repo_id", help=argparse.SUPPRESS)  # LeRobot has both
    parser.add_argument("--demo", action="store_true", help="open a small synthetic dataset")
    parser.add_argument(
        "--images",
        choices=("auto", "kitty", "blocks"),
        default="auto",
        help="how to draw pictures: sharp (kitty: Ghostty, Kitty) or as coloured blocks",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(arguments: Sequence[str] | None = None) -> int:
    parser = _parser()
    options = parser.parse_args(arguments)
    if options.worker:
        from lazylerobot.edit.worker import serve

        return serve()
    if options.demo + (options.dataset is not None) + (options.repo_id is not None) > 1:
        parser.error("use only one of these: a path, --repo-id, --demo")
    if options.demo:
        with tempfile.TemporaryDirectory(prefix="lazylerobot-") as folder:
            from lazylerobot import demo

            print("Making a synthetic dataset ...")
            return _run(demo.create(Path(folder) / "demo"), options.images)
    return _run(options.dataset, options.images, options.repo_id)


def _run(target: str | Path | None, images: str, repo_id: str | None = None) -> int:
    from lazylerobot.dataset.reader import Dataset, DatasetError
    from lazylerobot.media.terminal import detect
    from lazylerobot.remote.ssh import split_address

    address = split_address(target) if isinstance(target, str) else None
    try:
        if repo_id is not None:
            from lazylerobot.remote.hub import copy_here

            target = copy_here(repo_id)
        dataset = Dataset.open(target) if target and address is None else None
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
    if dataset is not None:
        return _show(dataset, terminal)[0]
    if repo_id is not None:
        return _from_hub(repo_id, terminal)
    if address is not None:
        return _there(*address, terminal)
    if terminal.remote:  # somebody has logged in here to use what is here
        from lazylerobot.dataset.places import ThisComputer

        return _choose(ThisComputer(), terminal)[0]
    return _choose_host(terminal)


def _from_hub(repo_id: str, terminal: Terminal) -> int:
    """A dataset that is on the Hugging Face Hub, and not on this computer."""
    from lazylerobot.dataset.reader import DatasetError
    from lazylerobot.remote.hub import Hub
    from lazylerobot.remote.place import open_dataset

    print(f"Opening {repo_id} on the Hugging Face Hub ... (ctrl+c: give up)", flush=True)
    try:
        with closing(Hub(repo_id)) as hub:
            return _show(open_dataset(hub.root), terminal)[0]
    except (DatasetError, OSError) as error:
        print(f"lazylerobot: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


@contextmanager
def _connected(host: str) -> Iterator[Place]:
    """Another computer. While connecting, the terminal is that of ssh, which may ask."""
    from lazylerobot.remote.place import OtherComputer
    from lazylerobot.remote.ssh import Connection

    print(f"Connecting to {host} ... (ctrl+c: give up)", flush=True)
    connection = Connection(host)
    try:
        yield OtherComputer(connection)
    finally:
        connection.close()


def _there(host: str, path: str, terminal: Terminal) -> int:
    """What is named on the command line, on another computer: a dataset, or only the computer."""
    from lazylerobot.dataset.places import resolve
    from lazylerobot.dataset.reader import DatasetError

    try:
        with _connected(host) as place:
            if not path:
                return _choose(place, terminal)[0]
            home = place.home()
            return _show(place.open(resolve(path, home, home)), terminal)[0]
    except (DatasetError, OSError) as error:
        print(f"lazylerobot: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _choose_host(terminal: Terminal) -> int:
    """Let the user choose a computer, and then datasets on it."""
    from lazylerobot.dataset.places import ThisComputer
    from lazylerobot.remote.ssh import hosts
    from lazylerobot.tui.hosts import ChooseHost

    problem = ""
    while True:
        screen = ChooseHost(hosts(), problem)
        host, problem = screen.run(), ""
        if host is None:
            return screen.return_code or 0
        try:
            if host:
                with _connected(host) as place:
                    code, went_back = _choose(place, terminal, can_go_back=True)
            else:
                code, went_back = _choose(ThisComputer(), terminal, can_go_back=True)
        except OSError as error:
            problem, went_back = str(error), True
        except KeyboardInterrupt:  # given up while connecting
            went_back = True
        if not went_back:
            return code


def _choose(place: Place, terminal: Terminal, can_go_back: bool = False) -> tuple[int, bool]:
    """Let the user choose a dataset, and then another one, until they have seen enough. Also
    says whether they want to choose another computer then."""
    from lazylerobot.remote.files import address_of
    from lazylerobot.tui.start import ChooseDataset

    folder = place.here()
    while True:
        start = ChooseDataset(place, folder, can_go_back)
        dataset = start.run()
        if dataset is None:
            return start.return_code or 0, start.went_back
        opened = address_of(dataset.root)
        code, last = _show(dataset, terminal, can_go_back=True)
        if last is None:
            return code, False
        # Links stay as the user knows them, unless what was saved is somewhere else.
        folder = start.here if address_of(last) == opened else PurePosixPath(last.parent)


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
