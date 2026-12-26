"""Carry over what roboloom records next to a dataset (``meta/roboloom*``).

``roboloom_episodes.jsonl`` names episodes by index, so its lines have to follow the
episodes when they are renumbered.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lazylerobot.plugins.base import KeptEpisode

EPISODES = "meta/roboloom_episodes.jsonl"
DESCRIPTION = "meta/roboloom.json"
CONFIGS = "meta/roboloom_config"


class RoboloomPlugin:
    name = "roboloom"

    def detect(self, root: Path) -> bool:
        return (root / DESCRIPTION).is_file() or (root / EPISODES).is_file()

    def carry_over(
        self, sources: Sequence[Path], target: Path, kept: Sequence[KeptEpisode]
    ) -> None:
        described = [root for root in sources if (root / DESCRIPTION).is_file()]
        if described:
            shutil.copy2(described[0] / DESCRIPTION, target / DESCRIPTION)
        for root in sources:  # the files are named by their content, so they can share a place
            if (root / CONFIGS).is_dir():
                shutil.copytree(root / CONFIGS, target / CONFIGS, dirs_exist_ok=True)
        records = {root: _read(root / EPISODES) for root in sources if (root / EPISODES).is_file()}
        if records:
            lines = [
                json.dumps(entry, default=str) + "\n"
                for episode in kept
                for entry in _renumbered(records.get(episode.dataset, {}), episode)
            ]
            (target / EPISODES).write_text("".join(lines))

    def labels(self, root: Path) -> dict[int, str]:
        if not (root / EPISODES).is_file():
            return {}
        labels = {}
        for index, entries in _read(root / EPISODES).items():
            # An episode can be judged when it is saved, and again later: the last one counts.
            judged = [entry["label"] for entry in entries if "label" in entry]
            if judged and judged[-1]:
                labels[index] = str(judged[-1])
        return labels


def _read(path: Path) -> dict[int, list[dict[str, Any]]]:
    lines: dict[int, list[dict[str, Any]]] = {}
    for line in path.read_text().splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue  # cut off by a crash: roboloom skips it too
        if isinstance(entry, dict) and isinstance(entry.get("episode"), int):
            if "saved" in entry:  # recorded again: what the index held before is gone
                lines[entry["episode"]] = []
            lines.setdefault(entry["episode"], []).append(entry)
    return lines


def _renumbered(
    records: dict[int, list[dict[str, Any]]], episode: KeptEpisode
) -> list[dict[str, Any]]:
    changed = []
    for entry in records.get(episode.source, []):
        copy = {**entry, "episode": episode.index}
        if "saved" in entry:
            copy.setdefault("source_episode", episode.source)
            if episode.task is not None:
                copy["task"] = episode.task
            if episode.trimmed:
                copy["frames"] = episode.end - episode.start
                copy["source_frames"] = [episode.start, episode.end]
        changed.append(copy)
    return changed
