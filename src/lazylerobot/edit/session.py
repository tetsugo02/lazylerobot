"""Staged edits. Nothing here touches the dataset; saving is a separate step."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal, get_args

from lazylerobot.remote.files import address_of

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


Side = Literal["start", "end"]
Flags = frozenset[Side]
"""The sides of an episode that somebody has yet to look at."""

SIDES: tuple[Side, ...] = get_args(Side)


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(base).expanduser() / "lazylerobot"


@dataclass
class EditSession:
    lengths: list[int]
    edits: dict[int, EpisodeEdit] = field(default_factory=dict)
    flags: dict[int, Flags] = field(default_factory=dict)
    """Episodes that start or end badly. These are notes: saving does nothing about them."""
    path: Path | None = None
    """Where the edits are kept between runs; None keeps them in memory only."""
    fingerprint: str = ""
    _undo: list[dict[int, tuple[EpisodeEdit, Flags]]] = field(default_factory=list, repr=False)

    @classmethod
    def for_dataset(cls, root: Path, lengths: list[int], fingerprint: str) -> EditSession:
        digest = hashlib.sha256(address_of(root).encode()).hexdigest()[:12]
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
            flags = {int(index): _flags(sides) for index, sides in raw.get("flags", {}).items()}
            self.edits = edits_from_json(raw["edits"])
            self.flags = {index: sides for index, sides in flags.items() if sides}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return

    def _store(self) -> None:
        if self.path is None:
            return
        if not self.edits and not self.flags:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        state = {
            "fingerprint": self.fingerprint,
            "edits": edits_to_json(self.edits),
            "flags": {str(index): sorted(sides) for index, sides in sorted(self.flags.items())},
        }
        temporary.write_text(json.dumps(state))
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

    def flags_of(self, episode: int) -> Flags:
        return self.flags.get(episode, frozenset())

    def _put_flags(self, episode: int, flags: Flags) -> None:
        if flags:
            self.flags[episode] = flags
        else:
            self.flags.pop(episode, None)

    def _step(self, previous: Mapping[int, tuple[EpisodeEdit, Flags]]) -> int:
        """Remember what a step has changed; returns in how many episodes."""
        changed = {
            episode: before
            for episode, before in previous.items()
            if (self.get(episode), self.flags_of(episode)) != before
        }
        if changed:
            self._undo.append(changed)
            self._store()
        return len(changed)

    def apply(
        self,
        episode: int,
        edit: EpisodeEdit,
        *,
        before: EpisodeEdit | None = None,
        settled: Side | None = None,
    ) -> bool:
        """Stage ``edit`` as one undoable step. ``before`` is the state a drag began from, and
        ``settled`` the side that has been decided on, which needs no flag any more."""
        previous = self.get(episode) if before is None else before, self.flags_of(episode)
        self._put(episode, edit)
        self._put_flags(episode, previous[1] - {settled})
        return bool(self._step({episode: previous}))

    def apply_many(self, edits: Mapping[int, EpisodeEdit], *, settled: Side | None = None) -> int:
        """Stage several edits as one undoable step; returns how many changed something."""
        previous = {episode: (self.get(episode), self.flags_of(episode)) for episode in edits}
        for episode, edit in edits.items():
            self._put(episode, edit)
            self._put_flags(episode, self.flags_of(episode) - {settled})
        return self._step(previous)

    def flag(self, episode: int, side: Side) -> bool:
        """Set or remove a flag as one undoable step; returns whether it is set now."""
        previous = self.get(episode), self.flags_of(episode)
        self._put_flags(episode, previous[1] ^ {side})
        self._step({episode: previous})
        return side in self.flags_of(episode)

    def flagged(self) -> list[tuple[int, Side]]:
        """All flags in order, but for episodes that are to be deleted anyway."""
        return [
            (episode, side)
            for episode, sides in sorted(self.flags.items())
            if not self.get(episode).deleted
            for side in SIDES
            if side in sides
        ]

    def restore_flags(self, flags: Mapping[int, Flags]) -> None:
        self.flags = {episode: sides for episode, sides in flags.items() if sides}
        self._store()

    def cut_many(self, episodes: Iterable[int], side: Side, frames: int) -> tuple[int, int]:
        """Cut the first or the last ``frames`` of what was recorded, as one undoable step.

        What has been cut already stays cut. Returns how many episodes were changed, and how
        many were left alone because too little of them would remain.
        """
        edits, too_short = {}, 0
        for episode in episodes:
            (first, last), length = self.kept(episode), self.lengths[episode]
            if side == "start":
                first = max(first, frames)
            else:
                last = min(last, length - frames)
            if last - first < min(MIN_FRAMES, length):
                too_short += 1
            else:
                edits[episode] = self.moved(episode, start=first, end=last)
        return self.apply_many(edits, settled=side), too_short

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
        for episode, (edit, flags) in step.items():
            self._put(episode, edit)
            self._put_flags(episode, flags)
        self._store()
        return list(step)

    def clear(self) -> None:
        self.edits.clear()
        self.flags.clear()
        self._undo.clear()
        self._store()


def _flags(sides: Iterable[str]) -> Flags:
    return frozenset(side for side in SIDES if side in sides)


def edits_to_json(edits: Mapping[int, EpisodeEdit]) -> dict[str, dict[str, Any]]:
    return {str(index): asdict(edit) for index, edit in sorted(edits.items())}


def edits_from_json(raw: Mapping[str, Mapping[str, Any]]) -> dict[int, EpisodeEdit]:
    return {int(index): EpisodeEdit(**edit) for index, edit in raw.items()}
