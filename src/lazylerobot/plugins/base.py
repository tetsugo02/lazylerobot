"""What a plugin does: keep a recorder's own files in step with an edited dataset."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class KeptEpisode:
    dataset: Path
    """The dataset it comes from."""
    source: int
    """Its index there."""
    index: int
    """Its index in the new dataset."""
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

    def carry_over(
        self, sources: Sequence[Path], target: Path, kept: Sequence[KeptEpisode]
    ) -> None:
        """Write the files into ``target``.

        ``sources`` are the datasets that have the files. There are several after a merge,
        and ``kept`` can then have episodes of datasets without them.
        """
        ...


@runtime_checkable
class LabelPlugin(SidecarPlugin, Protocol):
    """A plugin that also knows how the episodes have been judged."""

    def labels(self, root: Path) -> Mapping[int, str]:
        """A word for each episode that has one, such as ``success``."""
        ...
