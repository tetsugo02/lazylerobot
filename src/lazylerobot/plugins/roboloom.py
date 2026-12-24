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
COPIED = ("meta/roboloom.json", "meta/roboloom_config")


class RoboloomPlugin:
    name = "roboloom"

    def detect(self, root: Path) -> bool:
        return (root / "meta/roboloom.json").is_file() or (root / EPISODES).is_file()

    def carry_over(self, source: Path, target: Path, kept: Sequence[KeptEpisode]) -> list[str]:
        carried = []
        for relative in COPIED:
            origin, copy = source / relative, target / relative
            if origin.is_dir():
                shutil.copytree(origin, copy, dirs_exist_ok=True)
            elif origin.is_file():
                shutil.copy2(origin, copy)
            else:
                continue
            carried.append(relative)
        if (source / EPISODES).is_file():
            self._renumber(source / EPISODES, target / EPISODES, kept)
            carried.append(EPISODES)
        return carried

    @staticmethod
    def _renumber(source: Path, target: Path, kept: Sequence[KeptEpisode]) -> None:
        lines: dict[int, list[dict[str, Any]]] = {}
        for line in source.read_text().splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue  # cut off by a crash: roboloom skips it too
            if isinstance(entry, dict) and isinstance(entry.get("episode"), int):
                if "saved" in entry:  # recorded again: what the index held before is gone
                    lines[entry["episode"]] = []
                lines.setdefault(entry["episode"], []).append(entry)
        written = []
        for episode in kept:
            for entry in lines.get(episode.source, []):
                changed = {**entry, "episode": episode.index}
                if "saved" in entry:
                    changed.setdefault("source_episode", episode.source)
                    if episode.task is not None:
                        changed["task"] = episode.task
                    if episode.trimmed:
                        changed["frames"] = episode.end - episode.start
                        changed["source_frames"] = [episode.start, episode.end]
                written.append(json.dumps(changed, default=str) + "\n")
        target.write_text("".join(written))
