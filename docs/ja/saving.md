# 保存

保存には LeRobot が必要です．install の方法は [はじめに](get-started.md#install-it) にあります．

| | 保存（++ctrl+s++） | 名前を付けて保存（++w++） |
|---|---|---|
| 編集後の dataset | 元の dataset と入れ替わる | 指定した場所に置く |
| 元の dataset | 隣の `_backup/` に移る | そのまま残る |

![dataset を置き換える前の確認](images/save.png)

## 保存の流れ

```mermaid
flowchart LR
  A[元の dataset] --> B[結果を<br/>保存先の隣に作る]
  B --> C{LeRobot で読み込み<br/>元と比べる}
  C -->|同じ| D[確定する]
  C -->|違う| E[捨てる]
```

1. **削除**：LeRobot の `delete_episodes` が，印を付けた episode を除いた dataset を書き出します．削除する episode がなければ，dataset をコピーします．
2. **task の変更**：LeRobot の `modify_tasks` が行います．
3. **trim**：切り落とす frame を，data からも動画の file からも取り除きます．timestamp，index，数値の統計も合わせて直します．残る部分の動画は，[切れ目の数 frame](#trimmed-frames) を除いて，そのままコピーします．
4. **確認**：元と結果の両方を LeRobot で読み込みます．episode の数と長さに加えて，各 episode に残る最初と最後の frame の中身（映像，state，action，task）をすべて比べます．どの episode にも属さない frame が動画に残っていないことも確かめます．
5. **確定**：ここで初めて file を移動します．元の dataset には一切書き込みません．途中で失敗したときは，元の dataset も付けた印もそのまま残ります．

++escape++ を押すと，確定の直前までなら中止できます．dataset をもう1つ置けるだけの空き容量が必要で，始める前に確かめます．また，LeRobot は，動画を除いた data の表のコピーを `~/.cache/huggingface/datasets/` に残します．自動では消えません．

保存が終わると，新しい dataset を表示し，印は消えます．「名前を付けて保存」のあとは，元の dataset の印も消えます．

## 知っておいてほしいこと

**episode の番号が変わります．** episode 3 を削除すると，episode 4 が episode 3 になります．学習の設定やメモなど，番号で episode を指しているものを確認してください．trim では番号は変わりません．

**LeRobot が動画を encode し直すことがあります．** 1つの動画の file に複数の episode が入っていて，その一部を削除した場合です．このときは，確認でもわずかな違いを許します．

**trim した episode の，映像の統計は元のままです．** LeRobot はふつう，一部の frame から映像の統計を見積もっています．両端を切っても，ほとんど変わりません．

**切れ目の frame は encode し直すことがあります．** 動画の frame の多くは，前の frame との違いだけを記録していて，たどっていくと keyframe に着きます．残す最初の frame が keyframe でないときは，そこから次の keyframe の手前までを，dataset と同じ設定で encode し直します．LeRobot の既定の設定なら 1 frame です．設定が分からないときは，その動画の file 全体を encode し直します．

**LeRobot の形式に含まれない file は，引き継がれないことがあります．** episode を削除した場合は，形式外の file と `README.md` を引き継ぎません．削除していない場合に除くのは，dataset の直下の `images/`，`roboloom_spool/`，`.cache/` だけです．保存が終わると，直下と `meta/` のうち引き継がなかったものを表示します．`data/` と `videos/` の中にあったものは表示しません．recorder が書いた file なら，[plugin](recorders.md) で引き継げます．

**Hugging Face の cache（`snapshots/` の下）にある dataset は，置き換えられません．** 「名前を付けて保存」を使ってください．

## Hugging Face Hub にある dataset { #hub }

[Hub から開いた](get-started.md#hub) dataset は置き換えられないので，「名前を付けて保存」を使います．先に dataset 全体を，LeRobot が download を置く場所に取ってきます．次からは download し直しません．そのあとは上と同じ流れで，手元の PC に保存します．

保存先には，はじめ `~/.cache/huggingface/lerobot/<名前>_edited` が入っています．LeRobot が名前で探す場所なので，`--dataset.repo_id=<名前>_edited` ですぐに学習に使え，`lazylerobot --repo-id <名前>_edited` でまた開けます．Hub に置くには，保存したものを [upload](tools.md#upload) します．

## 切り落とした frame { #trimmed-frames }

切り落とした部分は，保存した dataset に残りません．そのため，upload もされません．`_backup/` に移した元の dataset には残っています．

!!! warning "lazylerobot 0.2.1 以前で trim した dataset"
    以前の version は，切り落とした frame を隠すだけでした．動画の file には残っていて，dataset を持つ人なら誰でも見られます．たとえば，撮影中に横切った人の映像です．

    取り除くには，dataset を開いて ++m++ を押し，[Remove trimmed frames from the videos](tools.md#unused) を選びます．ほかの編集を保存したときにも取り除きます．

    すでに upload した dataset は，きれいにしたものを上げ直すだけでは足りません．Hugging Face Hub は，古い file を repository の履歴に残します．repository を削除してから，新しく upload してください．ほかの人が download したものは消せません．

frame rate が途中で変わるなど，動画の file が想定と違う作りのときは，切り落とした frame が残ります．その場合は，保存のあとと upload の前に知らせます．

## 元に戻す

「保存」をすると，元の dataset が，隣の `_backup/<名前>_<日付>_<時刻>` に残ります．元に戻すには，これを移し直します．

```bash
mv my-dataset my-dataset-edited
mv _backup/my-dataset_20260131_120000 my-dataset
```

backup は自動では消えません．要らなくなったら消してください．
