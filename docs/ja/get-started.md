# はじめに

Linux か macOS と，[uv](https://docs.astral.sh/uv/) が必要です．Python 3.12 以上がなければ，uv が用意します．

## 試す

小さな合成 dataset を開きます．install は残りません．

```bash
uvx lazylerobot --demo
```

++space++ で再生し，一番下のバーの黄色い端を drag すると trim できます．++q++ で終了します．合成 dataset は，終了すると消えます．

[Hugging Face Hub](#hub) にある，実際の robot の dataset も開けます．

```bash
uvx lazylerobot --repo-id lerobot/svla_so100_stacking
```

## install する { #install-it }

=== "見て，保存もする"

    ```bash
    uv tool install "lazylerobot[lerobot]"
    ```

    LeRobot と PyTorch も入ります．Linux では数 GB になります．使うのは保存のときだけです．

=== "見るだけ"

    ```bash
    uv tool install lazylerobot
    ```

    dataset を見ることと，編集の印を付けることができます．印は覚えているので，あとから LeRobot を加えて保存できます．

=== "すでにある LeRobot の環境に入れる"

    ```bash
    uv pip install lazylerobot
    ```

    LeRobot 0.7 以上が `dataset` extra つきで入っている環境なら，そのまま保存できます．

## dataset を開く

```bash
lazylerobot path/to/dataset
```

`meta/`，`data/`，`videos/` が入っている directory を指定します．dataset は v3.0 形式に限ります．LeRobot は，指定がなければ `~/.cache/huggingface/lerobot/` に記録します．

### 起動してから探す { #choose }

path を付けずに起動すると，dataset を探して選ぶ画面から始まります．その前に，dataset がこの PC にあるか，[別の PC](terminals.md#from-here) にあるかを尋ねます．ssh で login した先では尋ねません．

```bash
lazylerobot
```

![2つの command と，入力に合う dataset の一覧](images/open.png)

| 入力 | 動作 |
|---|---|
| dataset の path | 開く |
| `cd folder`，または folder の path だけ | 移動する．`cd` だけなら home に移動する |
| `ls`，`ls folder` | folder を並べる．`●` が dataset |
| `pwd` | 今の場所を表示する |

++tab++ で名前を補完します．++up++ ++down++ で一覧の中を動き，++enter++ で選んだ行に決めます．空白を含む名前も，そのまま入力できます．++esc++ は入力を消し，空なら前の画面に戻るか，終了します．使える command はこれだけなので，ここで何かを変えたり消したりすることはありません．

dataset を見終わったら，++q++ でこの画面に戻り，別の dataset を開けます．++ctrl+c++ で終了します．`lazylerobot path/to/dataset` と起動したときは，++q++ でも終了します．

### Hugging Face Hub から開く { #hub }

Hub での名前を指定します．

```bash
lazylerobot --repo-id lerobot/svla_so100_stacking
```

読むのは見ている episode だけで，memory にだけ置きます．大きな dataset もすぐに開き，disk には何も残りません．付けた印は，新しい version が upload されるまで覚えています．[保存](saving.md#hub) するときは，dataset 全体を download します．

同じ名前の dataset が `~/.cache/huggingface/lerobot/` にあれば，LeRobot と同じように，そちらを開きます．LeRobot はここに記録するので，自分で記録したものも同じように開けます．最近の LeRobot は，名前に日時を付けます（例：`--repo-id me/my-dataset_20260131_120000`）．

非公開の dataset を見るには，一度 `hf auth login` で login するか，`HF_TOKEN` を設定してください．利用条件への同意を求める dataset では，先に Hub の page で同意してください．Hub の mirror を使うときは，`HF_ENDPOINT` にその address を設定します．

## 画面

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
| `--repo-id NAME` | [Hugging Face Hub](#hub) での名前で dataset を開く |
| `--demo` | 自分の dataset の代わりに合成 dataset を開く |
| `--images auto` | terminal に合わせて決める（既定） |
| `--images kitty` | くっきりした映像．対応が確認されていない terminal でも使う |
| `--images blocks` | 色つきの block |
| `--version` | version を表示する |

次は [見る・編集する](editing.md) です．
