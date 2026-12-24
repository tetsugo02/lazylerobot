# はじめに

Linux か macOS と，[uv](https://docs.astral.sh/uv/) が必要です．Python 3.12 以上がなければ，uv が用意します．

## 試す

小さな合成 dataset を開きます．install は残りません．

```bash
uvx --from git+https://github.com/tetsugo02/lazylerobot lazylerobot --demo
```

++space++ で再生し，一番下のバーの黄色い端を drag すると trim できます．++q++ で終了します．合成 dataset は，終了すると消えます．

## install する { #install-it }

=== "見て，保存もする"

    ```bash
    uv tool install "lazylerobot[lerobot] @ git+https://github.com/tetsugo02/lazylerobot"
    ```

    LeRobot と PyTorch も入ります．Linux では数 GB になります．使うのは保存のときだけです．

=== "見るだけ"

    ```bash
    uv tool install git+https://github.com/tetsugo02/lazylerobot
    ```

    dataset を見ることと，編集の印を付けることができます．印は覚えているので，あとから LeRobot を加えて保存できます．

=== "すでにある LeRobot の環境に入れる"

    ```bash
    uv pip install git+https://github.com/tetsugo02/lazylerobot
    ```

    LeRobot 0.7 以上が `dataset` extra つきで入っている環境なら，そのまま保存できます．

## dataset を開く

```bash
lazylerobot path/to/dataset
```

`meta/`，`data/`，`videos/` が入っている directory を指定します．dataset は v3.0 形式に限ります．LeRobot は，指定がなければ `~/.cache/huggingface/lerobot/` に記録します．

![画面：左に episode の一覧，右に2つの camera と curve とバー](images/screen.png)

| 場所 | 表示するもの |
|---|---|
| 左 | episode の一覧（長さと task） |
| 上 | 今の frame の，すべての camera |
| 中央 | 今の位置，残す範囲，task，curve |
| 下 | バー：上の段が今の位置，下の段が残す範囲 |

episode の一覧に付く印は，`✂` が trim，`✗` が削除，`✎` が task の変更です．表示するのは1つだけで，`✗`，`✂`，`✎` の順に優先します．

## option

| option | 動作 |
|---|---|
| `--demo` | 自分の dataset の代わりに合成 dataset を開く |
| `--images auto` | terminal に合わせて決める（既定） |
| `--images kitty` | くっきりした映像．対応が確認されていない terminal でも使う |
| `--images blocks` | 色つきの block |
| `--version` | version を表示する |

次は [見る・編集する](editing.md) です．
