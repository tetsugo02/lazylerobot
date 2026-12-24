"""Upload a dataset to the Hugging Face Hub, with the login the user already has."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from lazylerobot.backends import lerobot as backend
from lazylerobot.edit.worker import Task


@dataclass(frozen=True)
class Upload:
    repo_id: str
    private: bool = True
    license: str | None = "apache-2.0"
    """LeRobot's default."""

    @property
    def address(self) -> str:
        return f"https://huggingface.co/datasets/{self.repo_id}"


class UploadTask:
    def __init__(self, root: Path, upload: Upload, log: Path) -> None:
        self._task = Task("upload", {"root": str(root), **asdict(upload)}, log)

    def cancel(self) -> bool:
        return self._task.cancel()

    def run(self) -> Iterator[str]:
        """Yields what is being done."""
        for message in self._task.messages():
            if "progress" in message:
                yield str(message["progress"])


def perform(
    request: Mapping[str, Any], report: Callable[[str], None], _: Callable[[], None]
) -> dict[str, Any]:
    """What the child process does."""
    report(f"Uploading to {request['repo_id']}")
    backend.push_to_hub(
        Path(request["root"]), request["repo_id"], request["private"], request["license"]
    )
    return {}
