"""Choosing episodes with a condition in SQL."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import LENGTHS

from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit.filter import COLUMNS, EpisodeTable, FilterError, complete
from lazylerobot.edit.session import EditSession, EpisodeEdit
from lazylerobot.plugins import labels_of

LABELS = {0: "success", 1: "failure", 3: "success"}


@pytest.fixture
def table(original: Path) -> EpisodeTable:
    """Episodes of 40, 60, 30 and 50 frames, with every kind of mark."""
    session = EditSession(list(LENGTHS))
    session.apply(0, EpisodeEdit(start=20))
    session.apply(1, EpisodeEdit(deleted=True))
    session.apply(3, EpisodeEdit(task="机を拭く"))
    session.flag(0, "end")
    session.flag(2, "start")
    return EpisodeTable(Dataset.open(original), session, LABELS)


@pytest.mark.parametrize(
    ("condition", "episodes"),
    [
        ("", [0, 1, 2, 3]),
        ("  ", [0, 1, 2, 3]),
        ("episode BETWEEN 1 AND 2", [1, 2]),
        ("episode IN (0, 3)", [0, 3]),
        ("task LIKE '%PICK UP%'", [0, 2]),
        ("task LIKE '%机%'", [3]),
        ("task = 'stack the cubes'", [1]),
        ("seconds < 1", [0]),  # what is kept of it, as in the list
        ("frames >= 50", [1, 3]),
        ("deleted", [1]),
        ("trimmed", [0]),
        ("new_task", [3]),
        ("flagged", [0, 2]),
        ("bad_start", [2]),
        ("bad_end = true", [0]),
        ("NOT deleted AND NOT flagged", [3]),
        ("(deleted OR trimmed) AND label = 'failure'", [1]),
        ('label = "success"', [0, 3]),
        ("label IS NULL", [2]),
        ("label <> 'success'", [1]),
        ("seconds < (SELECT avg(seconds) FROM episodes)", [0, 2]),
        ("TRUE ORDER BY frames DESC", [1, 3, 2, 0]),
        ("order by seconds limit 2", [0, 2]),
        ("where flagged", [0, 2]),
        ("WHERE", [0, 1, 2, 3]),
        ("Seconds > 1.5 -- a note", [1, 3]),
        ("deleted UNION SELECT 99", [1]),
        ("seconds > 1000", []),
    ],
)
def test_conditions(table: EpisodeTable, condition: str, episodes: list[int]) -> None:
    assert table.where(condition) == episodes


@pytest.mark.parametrize(
    ("condition", "message"),
    [
        ("lenght < 5", "no such column: lenght"),
        ("cube", "no such column: cube"),
        ("seconds <", "not complete yet"),
        ("task LIKE '%cu", "unrecognized token"),
        ("seconds < 5 AN flagged", "syntax error"),
        ("1; DROP TABLE episodes", "one statement"),
        ("seconds < 5) OR (1", "syntax error"),
    ],
)
def test_conditions_that_cannot_be_read(table: EpisodeTable, condition: str, message: str) -> None:
    with pytest.raises(FilterError, match=message):
        table.where(condition)
    assert table.where("deleted") == [1]  # it still works


def test_names_are_completed() -> None:
    assert complete("sec") == "seconds"
    assert complete("NOT del") == "NOT deleted"
    assert complete("NOT DEL") == "NOT DELeted"
    assert complete("seconds < 5 AND bad_e") == "seconds < 5 AND bad_end"
    for nothing in ("", "seconds", "seconds < ", "task LIKE '%tas", "5", "no"):
        assert complete(nothing) is None
    assert all(complete(name[:-1]) is not None for name in COLUMNS)


def test_labels_of_roboloom(dataset: Path) -> None:
    assert labels_of(dataset) == {}
    lines = [
        {"episode": 0, "saved": "now", "label": "success"},
        {"episode": 1, "saved": "now", "label": None},
        {"episode": 2, "saved": "now", "label": "failure"},
        {"episode": 1, "label": "failure"},  # judged later
        {"episode": 2, "label": "success", "note": "looked again"},
        {"episode": 0, "saved": "again"},  # recorded anew: what was said before is gone
    ]
    path = dataset / "meta/roboloom_episodes.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines) + '{"episode": 3, "la')
    assert labels_of(dataset) == {1: "failure", 2: "success"}
