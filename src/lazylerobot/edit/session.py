"""Staged edits. Nothing here touches the dataset; saving is a separate step."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

MIN_FRAMES = 2
"""The shortest episode that can be kept: statistics need two frames."""


@dataclass(frozen=True)
class EpisodeEdit:
    start: int = 0
    """The first kept frame."""
    end: int | None = None
    """One past the last kept frame; None keeps up to the end."""
    deleted: bool = False
    task: str | None = None
    """The new task text; None keeps the recorded one."""

    def kept(self, length: int) -> tuple[int, int]:
        return self.start, length if self.end is None else self.end

    def is_trimmed(self, length: int) -> bool:
        return self.kept(length) != (0, length)

    @property
    def is_empty(self) -> bool:
        return self == EpisodeEdit()


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(base).expanduser() / "lazylerobot"


@dataclass
class EditSession:
    lengths: list[int]
    edits: dict[int, EpisodeEdit] = field(default_factory=dict)
    path: Path | None = None
    """Where the edits are kept between runs; None keeps them in memory only."""
    fingerprint: str = ""
    _undo: list[dict[int, EpisodeEdit]] = field(default_factory=list, repr=False)

    @classmethod
    def for_dataset(cls, root: Path, lengths: list[int], fingerprint: str) -> EditSession:
        digest = hashlib.sha256(str(root).encode()).hexdigest()[:12]
        session = cls(lengths, path=state_dir() / f"{root.name}-{digest}.json")
        session.fingerprint = fingerprint
        session._load()
        return session

    def _load(self) -> None:
        assert self.path is not None
        try:
            raw = json.loads(self.path.read_text())
            if raw["fingerprint"] != self.fingerprint:
                return  # the dataset has changed since: the indices may mean other episodes
            self.edits = edits_from_json(raw["edits"])
        except (OSError, ValueError, KeyError, TypeError):
            return

    def _store(self) -> None:
        if self.path is None:
            return
        if not self.edits:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"fingerprint": self.fingerprint, "edits": edits_to_json(self.edits)})
        )
        temporary.replace(self.path)

    def get(self, episode: int) -> EpisodeEdit:
        return self.edits.get(episode, EpisodeEdit())

    def kept(self, episode: int) -> tuple[int, int]:
        return self.get(episode).kept(self.lengths[episode])

    @property
    def dirty(self) -> bool:
        return bool(self.edits)

    def _put(self, episode: int, edit: EpisodeEdit) -> None:
        if edit.end is not None and edit.end >= self.lengths[episode]:
            edit = replace(edit, end=None)
        if edit.is_empty:
            self.edits.pop(episode, None)
        else:
            self.edits[episode] = edit

    def apply(self, episode: int, edit: EpisodeEdit, *, before: EpisodeEdit | None = None) -> bool:
        """Stage ``edit`` as one undoable step. ``before`` is the state a drag began from."""
        previous = self.get(episode) if before is None else before
        self._put(episode, edit)
        if self.get(episode) == previous:
            return False
        self._undo.append({episode: previous})
        self._store()
        return True

    def apply_many(self, edits: Mapping[int, EpisodeEdit]) -> int:
        """Stage several edits as one undoable step; returns how many changed something."""
        previous = {episode: self.get(episode) for episode in edits}
        for episode, edit in edits.items():
            self._put(episode, edit)
        changed = {e: before for e, before in previous.items() if self.get(e) != before}
        if changed:
            self._undo.append(changed)
            self._store()
        return len(changed)

    def preview(self, episode: int, edit: EpisodeEdit) -> None:
        """Show an edit while it is being dragged, without an undo step."""
        self._put(episode, edit)

    def moved(
        self, episode: int, *, start: int | None = None, end: int | None = None
    ) -> EpisodeEdit:
        """The episode's edit with one end of the kept range moved, as far as allowed."""
        first, last = self.kept(episode)
        length = self.lengths[episode]
        shortest = min(MIN_FRAMES, length)
        if start is not None:
            first = max(0, min(start, last - shortest))
        if end is not None:
            last = min(length, max(end, first + shortest))
        return replace(self.get(episode), start=first, end=last)

    def undo(self) -> list[int]:
        """Take back the last step; returns its episodes, none when there was no step."""
        if not self._undo:
            return []
        step = self._undo.pop()
        for episode, previous in step.items():
            self._put(episode, previous)
        self._store()
        return list(step)

    def clear(self) -> None:
        self.edits.clear()
        self._undo.clear()
        self._store()


def edits_to_json(edits: Mapping[int, EpisodeEdit]) -> dict[str, dict[str, Any]]:
    return {str(index): asdict(edit) for index, edit in sorted(edits.items())}


def edits_from_json(raw: Mapping[str, Mapping[str, Any]]) -> dict[int, EpisodeEdit]:
    return {int(index): EpisodeEdit(**edit) for index, edit in raw.items()}
