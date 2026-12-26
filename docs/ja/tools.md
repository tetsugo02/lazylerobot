# tool（merge，split など）

++m++ で，dataset 全体の tool の一覧を開きます．公式の `lerobot-edit-dataset` command と同じことを，主にその関数を使って行います．LeRobot が必要です．install の方法は [はじめに](get-started.md#install-it) にあります．

| tool | `lerobot-edit-dataset` での名前 | 結果 |
|---|---|---|
| [merge](#merge) | `merge` | 新しい dataset |
| [split](#split) | `split` | 複数の新しい dataset |
| [feature の削除](#remove-features) | `remove_feature` | 新しい dataset，または置き換え |
| [動画の再 encode](#encode) | `reencode_videos` | 新しい dataset，または置き換え |
| [画像から動画への変換](#encode) | `convert_image_to_video` | 新しい dataset |
| [統計の再計算](#statistics) | `recompute_stats` | 新しい dataset，または置き換え |
| [切り落とした frame を動画から除く](#unused) | | 新しい dataset，または置き換え |
| dataset の情報 | `info` | |
| [upload](#upload) | `--push_to_hub` | |

episode の削除と task の変更（`delete_episodes`，`modify_tasks`）は，[編集](editing.md) の画面で行います．

どの tool にも共通することが4つあります．

- **保存していない印は，先に反映します．** 反映したくないときは，先に取り消してください．
- **結果を確認します．** [保存](saving.md) と同じように，LeRobot で読み込んで元と比べます．置き換える場合は，元の dataset を `_backup/` に残します．
- **++escape++ で中止できます．** 結果を確定する直前までなら，何も変わりません．
- **Hub にある dataset は，先に download します．** [保存](saving.md#hub) と同じです．upload と *Remove trimmed frames* は，保存したものに対して使います．

## merge { #merge }

![加える dataset を選ぶ画面](images/merge.png)

一覧には，同じ directory にある dataset が並びます．ほかの場所の dataset は，下の欄に path を入力して加えます．開いている dataset の後ろに，選んだ順でつなぎます．

frame rate，robot，feature（shape と name も），動画の codec が同じでなければ merge できません．合わない dataset には，一覧に理由が出ます．片方にしかない feature は [削除](#remove-features) し，codec が違うときは片方を [再 encode](#encode) すると，合わせられます．

同じ設定で encode した動画は，camera ごとに大きな file にまとめます．設定が違う動画は，つなぐと時刻が壊れるため，別々の file のまま残します．

## split { #split }

![2つに分ける画面](images/split.png)

分けたものそれぞれに名前を付け，割合か episode の番号を書きます．

| 入力 | 結果 |
|---|---|
| `train 0.8, val 0.2` | 最初の 80% と残り |
| `train 80% val 10% test 10%` | 3つに分ける |
| `train 0-39, val 40-44 47` | 書いた episode だけ．ほかは含めない |

割合は，LeRobot と同じく episode の順に割り当てます．余った episode は最後のものに入ります．番号は，一覧に見えているものです．削除の印を付けた episode があっても変わりません．

[絞り込み](editing.md#filter) をしていると，表示中の episode が1つにまとめて入っています．たとえば，成功した episode だけの dataset を作れます．

結果は1つの directory の中に，それぞれの名前の directory として書き出します．開いている dataset は変わりません．

## feature の削除 { #remove-features }

camera や sensor など，要らない feature を選んで消します．`timestamp` のように LeRobot 自身が必要とするものは，一覧に出ません．

## 動画の再 encode と，画像から動画への変換 { #encode }

| 項目 | 内容 |
|---|---|
| codec | その machine で使えるもの |
| quality (crf) | 小さいほど高画質で，file は大きくなる |
| frames between keyframes | 2 なら，学習で必要な random access が速い．大きいほど file は小さくなる |
| preset | codec ごとの速さの設定（`8`，`slow` など） |
| files at the same time | 多いほど速く，memory を使う |

encode するたびに，画質は少し落ちます．depth map は encode し直しません．画像から動画への変換は，すべての camera が画像で保存されている dataset で使えます．

## 統計の再計算 { #statistics }

方策が入力を正規化するのに使う `meta/stats.json` を計算し直します．対象は，すべての数値の feature です．映像の統計は元のままです．LeRobot には映像の統計のための option がありますが，まだ動きません（0.7.1）．

「for actions relative to the state」は，`use_relative_actions` を使って学習するときだけ選んでください．chunk size は，方策と同じ値にします．

## 切り落とした frame を動画から除く { #unused }

[保存](saving.md#trimmed-frames) では，切り落とした frame を動画の file からも取り除きます．lazylerobot 0.2.1 以前では残っていて，dataset を持つ人なら誰でも見られます．この tool は，以前に trim した dataset から取り除きます．いくつ残っているかも表示します．

## upload { #upload }

dataset を [Hugging Face Hub](https://huggingface.co/datasets) に upload します．login している account を使います．まだなら，先に login してください．

```bash
hf auth login
```

- 新しく作る dataset は，指定しなければ**非公開**（private）です．
- upload するのは `data/`，`videos/`，`meta/` だけです．directory にあるほかの file は送りません．
- 同じ名前の dataset がすでにあると，同じ名前の file を置き換え，ほかの file は残します．公開・非公開の設定は変わりません．説明のページは，LeRobot が新しく書きます．
- license は，LeRobot の既定の `apache-2.0` です．違う場合は変えてください．
- 動画に [切り落とした frame](#unused) が残っていると，送る前に知らせます．

送る前に，もう一度確認します．一度公開したものは，download した人の手元からは消せません．
