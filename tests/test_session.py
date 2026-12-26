"""Staged edits and flags, without a screen."""

from __future__ import annotations

import json
from pathlib import Path

from lazylerobot.edit.session import EditSession, EpisodeEdit

START, END = frozenset({"start"}), frozenset({"end"})


def session() -> EditSession:
    return EditSession([40, 60, 10, 50])


def test_flags_are_no_edits_but_can_be_undone() -> None:
    edits = session()
    assert edits.flag(1, "end") and edits.flag(1, "start")
    assert not edits.dirty and edits.flagged() == [(1, "start"), (1, "end")]
    assert not edits.flag(1, "end")  # again: it is removed
    assert edits.undo() == [1] and edits.flags_of(1) == START | END
    edits.undo()
    edits.undo()
    assert not edits.flags and edits.undo() == []


def test_deciding_on_a_side_settles_its_flag() -> None:
    edits = session()
    edits.flag(0, "start")
    edits.flag(0, "end")
    edits.apply(0, edits.moved(0, start=5), settled="start")
    assert edits.flags_of(0) == END
    edits.undo()
    assert edits.flags_of(0) == START | END and not edits.dirty
    # Also when it turns out that nothing has to be cut.
    assert edits.apply(0, edits.moved(0, end=40), settled="end")
    assert edits.flags_of(0) == START and not edits.dirty


def test_episodes_to_be_deleted_need_no_look() -> None:
    edits = session()
    edits.flag(0, "start")
    edits.apply(0, EpisodeEdit(deleted=True))
    assert edits.flagged() == []


def test_cutting_many_is_one_step() -> None:
    edits = session()
    edits.apply(0, EpisodeEdit(start=20))
    edits.flag(1, "start")
    edits.flag(2, "start")
    assert edits.cut_many(range(4), "start", 9) == (2, 1)
    assert [edits.kept(n) for n in range(4)] == [(20, 40), (9, 60), (0, 10), (9, 50)]
    assert edits.flagged() == [(2, "start")]  # it is too short, so it is still to be looked at
    assert edits.undo() == [1, 3]
    assert [edits.kept(n) for n in range(4)] == [(20, 40), (0, 60), (0, 10), (0, 50)]
    assert edits.flagged() == [(1, "start"), (2, "start")]
    assert edits.cut_many([2], "end", 8) == (1, 0)
    assert edits.kept(2) == (0, 2)
    assert edits.cut_many([0], "end", 19) == (0, 1)  # one frame would be left
    assert edits.cut_many([0], "end", 18) == (1, 0)


def test_flags_are_remembered(tmp_path: Path) -> None:
    lengths = [40, 60]
    edits = EditSession.for_dataset(tmp_path, lengths, "one")
    edits.flag(1, "end")
    assert EditSession.for_dataset(tmp_path, lengths, "one").flags == {1: END}
    assert not EditSession.for_dataset(tmp_path, lengths, "other").flags
    edits.undo()
    assert edits.path is not None and not edits.path.exists()


def test_marks_of_older_versions_are_read(tmp_path: Path) -> None:
    edits = EditSession.for_dataset(tmp_path, [40], "one")
    edits.apply(0, EpisodeEdit(start=3))
    assert edits.path is not None
    state = json.loads(edits.path.read_text())
    del state["flags"]
    edits.path.write_text(json.dumps(state))
    again = EditSession.for_dataset(tmp_path, [40], "one")
    assert again.get(0) == EpisodeEdit(start=3) and not again.flags
