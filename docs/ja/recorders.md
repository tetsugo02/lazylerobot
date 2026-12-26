# 自分の recorder に対応する

dataset を記録する program の中には，episode ごとの label など，独自の file を dataset と一緒に書くものがあります．LeRobot はその file を知らないので，episode を削除したり trim したりすると，中身が合わなくなります．plugin を使うと，編集に合わせて直せます．

[roboloom](https://github.com/tetsugo02/roboloom) には対応済みです．`meta/roboloom.json`，`meta/roboloom_config/`，`meta/roboloom_episodes.jsonl` を引き継ぎ，記録を新しい episode の番号に合わせます．

## plugin を書く

plugin は，名前と2つの method を持つ class です．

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

`detect` は，その dataset に recorder の file があるかを返します．`carry_over` は，新しい dataset に file を書きます．

`kept` には，新しい dataset の episode が順に1つずつ入っています．

| field | 内容 |
|---|---|
| `dataset` | 元の dataset の directory |
| `source` | 元の dataset での episode の番号 |
| `index` | 新しい dataset での番号 |
| `start`，`end` | 残した frame の範囲（`end` は含まない） |
| `trimmed` | frame を切ったかどうか |
| `task` | 新しい task．変えていなければ `None` |

`sources` は，その file を持つ dataset です．[merge](tools.md#merge) のとき以外は1つです．merge では，file を持たない dataset の episode が `kept` に入ることもあります．

`carry_over` は，ほかの処理がすべて終わったあと，確認の前に呼ばれます．読むのは `sources` から，書くのは `target` だけにしてください．

episode の成否などを recorder が記録しているなら，次の method も加えてください．`label` で [絞り込み](editing.md#filter) ができるようになります．

```python
    def labels(self, root: Path) -> dict[int, str]:
        """A word for each episode that has one, such as "success"."""
        lines = (root / "meta/labels.txt").read_text().splitlines()
        return {index: line for index, line in enumerate(lines) if line}
```

今のところ，plugin は lazylerobot の一部です．class を `src/lazylerobot/plugins/` に置き，その instance（例：`MyRecorderPlugin()`）を同じ場所の `__init__.py` の `PLUGINS` に加えて，[pull request](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md) を送ってください．[roboloom 用の plugin](https://github.com/tetsugo02/lazylerobot/blob/main/src/lazylerobot/plugins/roboloom.py) が，そのまま見本になります．
