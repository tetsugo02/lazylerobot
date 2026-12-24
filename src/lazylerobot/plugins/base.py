"""What a plugin does: keep a recorder's own files in step with an edited dataset."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class KeptEpisode:
    source: int
    """Its index before the edit."""
    index: int
    """Its index after the edit."""
    start: int
    end: int
    trimmed: bool
    task: str | None
    """The new task, when it was changed."""


class SidecarPlugin(Protocol):
    name: str

    def detect(self, root: Path) -> bool:
        """Does this dataset have the recorder's files?"""
        ...

    def carry_over(self, source: Path, target: Path, kept: Sequence[KeptEpisode]) -> list[str]:
        """Write the files into ``target``; returns their paths relative to it."""
        ...
