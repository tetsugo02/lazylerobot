# 适配你的录制工具

有些录制数据集的程序会在数据集里写入自己的文件，例如每个 episode 的标签。LeRobot 不认识这些文件，所以删除或裁剪 episode 之后，它们就与数据对不上了。插件可以让它们保持一致。

已支持 [roboloom](https://github.com/tetsugo02/roboloom)：会保留 `meta/roboloom.json`、`meta/roboloom_config/` 和 `meta/roboloom_episodes.jsonl`，并让其中的记录跟随对应的 episode。

## 编写插件

插件是一个类，包含一个名称和两个方法：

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

`detect` 判断数据集中是否有该录制工具的文件；`carry_over` 把这些文件写入新数据集。

`kept` 按顺序包含新数据集中的每个 episode：

| 字段 | 含义 |
|---|---|
| `dataset` | 它所来自的数据集目录 |
| `source` | 在原数据集中的 episode 编号 |
| `index` | 在新数据集中的编号 |
| `start`、`end` | 保留的帧范围，不包含 `end` |
| `trimmed` | 是否剪掉了帧 |
| `task` | 新的任务；没有修改时为 `None` |

`sources` 是带有这些文件的数据集。除了[合并](tools.md#merge)之外，只有一个。合并时，`kept` 中也可能有来自不带这些文件的数据集的 episode。

`carry_over` 在其他处理全部完成之后、检查之前运行。请只从 `sources` 读取，只向 `target` 写入。

如果你的录制工具记录了 episode 的成败，可以再加一个方法，这样就能按 `label` [筛选](editing.md#filter)：

```python
    def labels(self, root: Path) -> dict[int, str]:
        """A word for each episode that has one, such as "success"."""
        lines = (root / "meta/labels.txt").read_text().splitlines()
        return {index: line for index, line in enumerate(lines) if line}
```

目前插件是 lazylerobot 的一部分。请把类放在 `src/lazylerobot/plugins/` 中，把它的实例（例如 `MyRecorderPlugin()`）加入该目录下 `__init__.py` 的 `PLUGINS`，然后提交 [pull request](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md)。[roboloom 的插件](https://github.com/tetsugo02/lazylerobot/blob/main/src/lazylerobot/plugins/roboloom.py)是一个完整的示例。
