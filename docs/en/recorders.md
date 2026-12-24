# Support your recorder

Some programs that record datasets write files of their own next to it, such as a label for each
episode. LeRobot does not know them, and when episodes are deleted or trimmed they no longer fit.
A plugin keeps them in step.

[roboloom](https://github.com/tetsugo02/roboloom) is supported: its `meta/roboloom.json`,
`meta/roboloom_config/` and `meta/roboloom_episodes.jsonl` are carried over, and the records follow
their episodes.

## Write a plugin

A plugin is a class with a name and two methods:

```python
from collections.abc import Sequence
from pathlib import Path

from lazylerobot.plugins.base import KeptEpisode


class MyRecorderPlugin:
    name = "my recorder"

    def detect(self, root: Path) -> bool:
        """Does this dataset have the recorder's files?"""
        return (root / "meta/labels.txt").is_file()

    def carry_over(self, source: Path, target: Path, kept: Sequence[KeptEpisode]) -> list[str]:
        """Write the files into the new dataset; return their paths in it."""
        labels = (source / "meta/labels.txt").read_text().splitlines()
        lines = [labels[episode.source] for episode in kept]
        (target / "meta/labels.txt").write_text("\n".join(lines) + "\n")
        return ["meta/labels.txt"]
```

`kept` has one entry for every episode of the new dataset, in order:

| Field | |
|---|---|
| `source` | the number of the episode before the edit |
| `index` | its number after the edit |
| `start`, `end` | the frames that are kept, `end` not included |
| `trimmed` | whether any frames were cut |
| `task` | the new task, or `None` when it was not changed |

`carry_over` runs after everything else and before the check. Read from `source` and write to
`target` only.

Plugins are part of lazylerobot for now. Put the class in `src/lazylerobot/plugins/`, add an
instance of it, such as `MyRecorderPlugin()`, to `PLUGINS` in `__init__.py` there, and send a
[pull request](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md). The
[one for roboloom](https://github.com/tetsugo02/lazylerobot/blob/main/src/lazylerobot/plugins/roboloom.py)
is a complete example.
