"""Choose episodes with a condition in SQL, such as ``seconds < 5 AND NOT deleted``.

Marks are in no file until they are saved. So the condition is not put to the files of the
dataset, but to a small table in memory with what is known of each episode at the moment.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from contextlib import suppress

from lazylerobot.dataset.reader import Dataset
from lazylerobot.edit.session import EditSession

COLUMNS = {
    "episode": "INTEGER",
    "task": "TEXT",
    "seconds": "REAL",
    "frames": "INTEGER",
    "deleted": "INTEGER",
    "trimmed": "INTEGER",
    "new_task": "INTEGER",
    "flagged": "INTEGER",
    "bad_start": "INTEGER",
    "bad_end": "INTEGER",
    "label": "TEXT",
}
"""What a condition can be about, with the types of SQLite. Lengths and tasks are as they are
shown, with the edits."""


class FilterError(ValueError):
    """The condition cannot be read; the message says why."""


def without_where(condition: str) -> str:
    """``WHERE`` is there already, but easily written once more."""
    return re.sub(r"^\s*where\b", "", condition, flags=re.IGNORECASE).strip()


class EpisodeTable:
    """The episodes as they were when it was made: later edits are not in it."""

    def __init__(self, dataset: Dataset, session: EditSession, labels: Mapping[int, str]) -> None:
        self._count = len(dataset.episodes)
        self._connection = sqlite3.connect(":memory:")
        # Text in double quotes is a mistake in SQL, but a common one. Not every build of
        # SQLite lets it pass unless it is told to, and an old one cannot be told.
        with suppress(AttributeError, sqlite3.Error):
            self._connection.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, True)
        columns = ", ".join(f"{name} {kind}" for name, kind in COLUMNS.items())
        self._connection.execute(f"CREATE TABLE episodes ({columns})")
        rows = []
        for episode in dataset.episodes:
            edit, flags = session.get(episode.index), session.flags_of(episode.index)
            start, end = edit.kept(episode.length)
            rows.append(
                (
                    episode.index,
                    edit.task or episode.task,
                    (end - start) / dataset.fps,
                    end - start,
                    edit.deleted,
                    edit.is_trimmed(episode.length),
                    edit.task is not None,
                    bool(flags),
                    "start" in flags,
                    "end" in flags,
                    labels.get(episode.index),
                )
            )
        places = ", ".join("?" for _ in COLUMNS)
        self._connection.executemany(f"INSERT INTO episodes VALUES ({places})", rows)

    def __del__(self) -> None:
        self._connection.close()

    def where(self, condition: str) -> list[int]:
        """The numbers of the episodes for which it holds: in order, or in that of an
        ``ORDER BY`` at its end. An empty condition holds for all of them."""
        condition = without_where(condition)
        if not condition:
            return list(range(self._count))
        if re.match(r"(order\s+by|limit)\b", condition, flags=re.IGNORECASE):
            condition = f"TRUE {condition}"
        try:
            found = self._connection.execute(
                f"SELECT episode FROM episodes WHERE {condition}"
            ).fetchall()
        except (sqlite3.Error, sqlite3.Warning) as error:
            incomplete = str(error) == "incomplete input"
            raise FilterError("not complete yet" if incomplete else str(error)) from error
        # A UNION could bring in anything.
        numbers = (n for (n,) in found if isinstance(n, int) and 0 <= n < self._count)
        return list(dict.fromkeys(numbers))


def complete(text: str) -> str | None:
    """The text with the name of a column at its end completed; None when there is nothing
    to complete."""
    found = re.search(r"[A-Za-z_]+$", text)
    if found is None or text.count("'") % 2 or text.count('"') % 2:
        return None
    word = found[0].lower()
    for name in COLUMNS:
        if name.startswith(word) and name != word:
            return text + name[len(word) :]
    return None
