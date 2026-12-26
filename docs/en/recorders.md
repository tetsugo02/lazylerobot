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

    def carry_over(
        self, sources: Sequence[Path], target: Path, kept: Sequence[KeptEpisode]
    ) -> None:
        """Write the files into the new dataset."""
        labels = {root: (root / "meta/labels.txt").read_text().splitlines() for root in sources}
        lines = [
            labels[episode.dataset][episode.source] if episode.dataset in labels else ""
            for episode in kept
        ]
        (target / "meta/labels.txt").write_text("\n".join(lines) + "\n")
```

`kept` has one entry for every episode of the new dataset, in order:

| Field | |
|---|---|
| `dataset` | the directory of the dataset it comes from |
| `source` | the number of the episode there |
| `index` | its number in the new dataset |
| `start`, `end` | the frames that are kept, `end` not included |
| `trimmed` | whether any frames were cut |
| `task` | the new task, or `None` when it was not changed |

`sources` are the datasets that have the files. There is one, except after a
[merge](tools.md#merge). A merge can also bring episodes of datasets without them.

`carry_over` runs after everything else and before the check. Read from `sources` and write to
`target` only.

If your recorder notes how an episode went, add a method for it. People can then
[filter](editing.md#filter) by `label`:

```python
    def labels(self, root: Path) -> dict[int, str]:
        """A word for each episode that has one, such as "success"."""
        lines = (root / "meta/labels.txt").read_text().splitlines()
        return {index: line for index, line in enumerate(lines) if line}
```

Plugins are part of lazylerobot for now. Put the class in `src/lazylerobot/plugins/`, add an
instance of it, such as `MyRecorderPlugin()`, to `PLUGINS` in `__init__.py` there, and send a
[pull request](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md). The
[one for roboloom](https://github.com/tetsugo02/lazylerobot/blob/main/src/lazylerobot/plugins/roboloom.py)
is a complete example.
