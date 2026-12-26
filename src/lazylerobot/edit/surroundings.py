"""What has to be known of the computer that has a dataset, before something is done there."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any

import av

from lazylerobot.backends import lerobot as backend
from lazylerobot.dataset.places import resolve
from lazylerobot.dataset.reader import INFO, Dataset
from lazylerobot.edit import save as saving
from lazylerobot.edit import trim
from lazylerobot.edit.session import state_dir
from lazylerobot.edit.worker import SaveError, Task
from lazylerobot.remote.files import RemotePath, needs_download

LOG = state_dir() / "save.log"
QUESTIONS_LOG = state_dir() / "questions.log"

CODECS = {
    "libsvtav1": "AV1 (libsvtav1), LeRobot's default",
    "h264": "H.264, fast to decode",
    "hevc": "HEVC (H.265)",
    "libaom-av1": "AV1 (libaom), slow",
    "h264_videotoolbox": "H.264 on Apple hardware",
    "hevc_videotoolbox": "HEVC on Apple hardware",
}


def available_codecs() -> dict[str, str]:
    found = {}
    for name, label in CODECS.items():
        try:
            av.codec.Codec(name, "w")
        except ValueError:
            continue
        found[name] = label
    return found


def read_info(root: Path) -> dict[str, Any] | None:
    try:
        info: dict[str, Any] = json.loads((root / INFO).read_text())
    except (OSError, ValueError):
        return None
    return info if info.get("total_episodes") and "features" in info else None


class Surroundings:
    """Those of a dataset on this computer. Each thing is found out when it is asked for."""

    host = ""
    to_download = 0
    """Bytes that have to be fetched before the work can begin."""

    def __init__(self, root: Path) -> None:
        self.root = root

    @cached_property
    def can_save(self) -> bool:
        """Whether LeRobot is there."""
        return backend.is_available()

    @cached_property
    def is_replaceable(self) -> bool:
        return saving.is_replaceable(self.root)

    @cached_property
    def backups(self) -> str:
        """The folder into which the original goes when it is replaced."""
        return str(saving.backup_path(self.root).parent)

    @cached_property
    def size(self) -> int:
        return saving.size_on_disk(self.root)

    @cached_property
    def video_sizes(self) -> dict[str, int]:
        """The size of the videos of each camera."""
        folders = [f for f in (self.root / "videos").glob("*") if f.is_dir()]
        return {f.name: sum(p.stat().st_size for p in f.rglob("*.mp4")) for f in folders}

    @cached_property
    def codecs(self) -> dict[str, str]:
        """With which video can be encoded there, and what they are called."""
        return available_codecs()

    @cached_property
    def nearby(self) -> dict[Path, dict[str, Any]]:
        """The datasets in the same folder, with what their ``info.json`` says."""
        found = {}
        for path in sorted(self.root.parent.iterdir()):
            if path != self.root and not path.name.startswith("."):
                info = read_info(path)
                if info is not None:
                    found[path] = info
        return found

    @cached_property
    def unused_frames(self) -> int:
        return trim.unused_frames(Dataset.open(self.root))

    def hub_account(self) -> str | None:
        return backend.hub_account()

    def hub_visibility(self, repo_id: str) -> str | None:
        return backend.hub_visibility(repo_id)

    def path(self, text: str) -> Path:
        """What the user means with a path."""
        return Path(text).expanduser().resolve()

    def new_name(self, suffix: str) -> str:
        """Where a dataset that is made from this one goes, unless the user wants it elsewhere."""
        return f"{self.root}{suffix}"


AT_ONCE = ("can_save", "is_replaceable", "backups", "size", "video_sizes", "codecs", "nearby")
"""What another computer is asked for in one go. It takes no longer than one of them."""


class OtherSurroundings(Surroundings):
    """Those of a dataset on another computer. To be made in the background: it is asked."""

    root: RemotePath

    def __init__(self, root: RemotePath) -> None:
        super().__init__(root)
        self.host = root.files.host
        known = self._ask("look")
        known["nearby"] = {root.with_segments(p): info for p, info in known["nearby"].items()}
        vars(self).update(known)

    def _ask(self, question: str, **more: object) -> Any:
        for message in Task(
            "ask", self.root, {"question": question, **more}, QUESTIONS_LOG
        ).messages():
            if "done" in message:
                return message["done"]
        raise SaveError(f"{self.host} did not answer")

    @cached_property
    def unused_frames(self) -> int:
        return int(self._ask("unused_frames"))

    def hub_account(self) -> str | None:
        account: str | None = self._ask("hub_account")
        return account

    def hub_visibility(self, repo_id: str) -> str | None:
        found: str | None = self._ask("hub_visibility", repo_id=repo_id)
        return found

    def path(self, text: str) -> Path:
        home = PurePosixPath(self.root.files.source.real(".").result())
        return self.root.with_segments(resolve(text, home, home)).resolve()


class HubSurroundings(Surroundings):
    """Those of a dataset on the Hugging Face Hub, which is downloaded to work on it: what
    matters then is this computer. To be made in the background: the Hub is asked."""

    root: RemotePath

    def __init__(self, root: RemotePath) -> None:
        super().__init__(root)
        from lazylerobot.remote.hub import Hub, home

        hub = root.files.source
        assert isinstance(hub, Hub)
        self._sizes = hub.sizes()
        self._place = home() / hub.repo_id
        self.to_download = self.size

    @cached_property
    def is_replaceable(self) -> bool:
        return False

    @cached_property
    def size(self) -> int:
        return sum(self._sizes.values())

    @cached_property
    def video_sizes(self) -> dict[str, int]:
        sizes: Counter[str] = Counter()
        for name, size in self._sizes.items():
            if name.startswith("videos/") and name.endswith(".mp4"):
                sizes[name.split("/")[1]] += size
        return dict(sizes)

    @cached_property
    def nearby(self) -> dict[Path, dict[str, Any]]:
        return {}

    def new_name(self, suffix: str) -> str:
        """Where LeRobot looks for a dataset of that name."""
        return f"{self._place}{suffix}"


def look_around(root: Path) -> Surroundings:
    if needs_download(root):
        return HubSurroundings(root)
    return OtherSurroundings(root) if isinstance(root, RemotePath) else Surroundings(root)


def perform(
    request: Mapping[str, Any], report: Callable[[str], None], _: Callable[[], None]
) -> Any:
    """What the process on the other computer does."""
    here = Surroundings(Path(request["root"]))
    match request["question"]:
        case "look":
            known = {name: getattr(here, name) for name in AT_ONCE}
            return {**known, "nearby": {str(p): info for p, info in here.nearby.items()}}
        case "unused_frames":
            return here.unused_frames
        case "hub_account":
            return here.hub_account()
        case "hub_visibility":
            return here.hub_visibility(request["repo_id"])
    raise SaveError(f"it does not know {request['question']}")
