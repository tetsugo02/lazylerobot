<p align="center">
  <img src="docs/shared/images/icon.svg" width="128" alt="lazylerobot：黄色い背景に，眠そうな白い robot の頭">
</p>

<h1 align="center">lazylerobot</h1>

<p align="center">
  <a href="https://github.com/huggingface/lerobot">LeRobot</a> の dataset を，terminal の中で整理する tool です．<br>
  映像を見ながら trim し，失敗した episode を消せます．SSH 越しでも使えます．
</p>

<p align="center">
  <a href="README.md">English</a> | <b>日本語</b> | <a href="README.zh-CN.md">简体中文</a>
  · Docs: <a href="https://tetsugo02.github.io/lazylerobot/en/">English</a> | <a href="https://tetsugo02.github.io/lazylerobot/ja/">日本語</a> | <a href="https://tetsugo02.github.io/lazylerobot/zh/">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml/badge.svg?branch=main" alt="Tests"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/docs.yml"><img src="https://github.com/tetsugo02/lazylerobot/actions/workflows/docs.yml/badge.svg?branch=main" alt="Documentation"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.12.json" alt="Python 3.12"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.13.json" alt="Python 3.13"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.14.json" alt="Python 3.14"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg" alt="License: Apache 2.0"></a>
</p>

![episode の最初に映り込んだ手を，バーの端を drag して切り落とし，次の episode に削除の印を付けて，dataset を保存する様子](docs/shared/images/demo.gif)

<p align="center"><sub>LeRobot の team が公開している dataset です：<a href="https://huggingface.co/datasets/lerobot/svla_so100_stacking">lerobot/svla_so100_stacking</a>（Apache-2.0）</sub></p>

すべての camera の映像を関節の curve と並べて再生し，episode の両端を drag して trim し，失敗した episode を消して保存できます．browser も server も port の転送も要りません．手元の PC でも SSH 先でも，同じように動きます．

> 独立した project です．Hugging Face や LeRobot の team の公式 tool ではありません．

## 特徴

- **見ながら切れる**：すべての camera が関節の curve と同期して動きます．Ghostty と Kitty ではくっきりした映像，それ以外では色つきの block で表示します．
- **mouse で trim**：バーの端を drag するか，`i` と `o` を押します．encode し直すのは切れ目の数 frame だけなので，速く，ほかの部分の画質は変わりません．
- **先に旗，あとで trim**：全部の episode をひと通り見ながら，始まりや終わりが悪いものにキー1つで旗を付けます．あとで旗から旗へ移動して切るか，まとめて切ります．
- **SQL で絞り込み**：`seconds < 5 AND NOT deleted` や `label = 'success'` のような条件に合う episode だけを表示し，まとめて trim，削除，書き出しができます．
- **削除，task の変更，取り消し**：episode に削除の印を付けたり，task を変えたりできます．どの操作も1つずつ取り消せます．
- **merge，split など**：公式の `lerobot-edit-dataset` の機能をすべて使えます．dataset の merge と split，feature の削除，動画の再 encode，画像から動画への変換，統計の再計算，upload ができます．
- **安心して保存できる**：結果を LeRobot で読み込み，元の dataset と比べてから確定します．元の dataset は backup として残ります．
- **SSH で快適**：手元の PC から，別の PC にある dataset を開けます．送るのは見ている episode だけで，保存は dataset がある PC で行います．SSH 先で起動した場合は，映像を回線の速さに合わせて調整します．
- **Hub から直接開ける**：Hugging Face Hub にある dataset を，名前だけで開けます．読むのは見ている所だけなので，9万5千 episode の dataset でも数秒で開きます．download するのは保存するときです．

## 公式 tool との違い

LeRobot にも，dataset のための tool があります．lazylerobot では，見ることと編集することを同じ画面でできます．

| | 映像を見る | 削除 | 見ながら trim | SSH 越し |
|---|---|---|---|---|
| [`lerobot-dataset-viz`](https://huggingface.co/docs/lerobot/using_dataset_tools) | ✓ 1 episode ずつ起動 | – | – | port か copy が必要 |
| [web の visualizer](https://huggingface.co/spaces/lerobot/visualize_dataset) | ✓ Hub にある dataset | 印を付けるだけ | – | – |
| [`lerobot-edit-dataset`](https://huggingface.co/docs/lerobot/using_dataset_tools) | – | ✓ 番号で指定 | – | ✓ |
| **lazylerobot** | ✓ | ✓ | ✓ | ✓ |

LeRobot 0.7.1 の時点の比較です．web の visualizer では，印を付けた episode を削除する command が表示され，それを自分で実行します．公式 tool の方が向くこともあります．robot の 3D 表示や動きの分析には web の visualizer，script からの一括処理には `lerobot-edit-dataset` が便利です．lazylerobot も，episode の削除には LeRobot 自身の関数を使っています．

## Quick start

Linux か macOS と，[uv](https://docs.astral.sh/uv/) が必要です．Python 3.12 以上がなければ，uv が用意します．まずは何も install せずに，小さな合成 dataset や，Hugging Face Hub にある LeRobot の team の dataset で試せます．

```bash
uvx lazylerobot --demo
uvx lazylerobot --repo-id lerobot/svla_so100_stacking
```

保存に必要なもの（LeRobot と PyTorch．大きめです）も含めて install します．

```bash
uv tool install "lazylerobot[lerobot]"
lazylerobot path/to/dataset
```

`path/to/dataset` には，`meta/` が入っている directory を指定します．dataset は v3.0 形式に限ります．見ることと，編集の印を付けることだけなら，`[lerobot]` は要りません．

path を付けずに `lazylerobot` だけで起動すると，`cd`，`ls`，`pwd` と `tab` の補完で dataset を探してから開けます．ssh でつながる別の PC にある dataset も，`lazylerobot robot-pc:path/to/dataset` で開けます．`--repo-id somebody/something` と付けると，Hub にある dataset や，LeRobot がその名前で手元に記録した dataset を開きます．

## キー操作

| キー | 動作 |
|---|---|
| `space` | 再生 / 一時停止 |
| `,` `.` または `←` `→` | 1 frame 移動（`shift` と一緒に押すと 10 frame） |
| `↑` `↓` または `k` `j` | 前 / 次の episode |
| `i` / `o` / `x` | 今の frame より前を切る / 後ろを切る / trim をやめる |
| `b` / `e` | 始まり / 終わりが悪いという旗を付けて次へ（`n` / `N`：旗へ移動） |
| `I` / `O` | 多くの episode の始まり / 終わりをまとめて切る |
| `/` / `D` | episode を絞り込む / 表示中のすべてに削除の印 |
| `d` / `t` | 削除の印 / task の変更（`T`：まとめて変更） |
| `m` | tool：merge，split など |
| `c` | 表示する curve を選ぶ（`a`：全部 / なし） |
| `u` | 取り消し |
| `ctrl+s` / `w` | 保存 / 名前を付けて保存 |
| `?` / `q` | help / 終了（path なしで起動したときは，別の dataset を選ぶ） |

mouse では，curve かバーの上の段を drag すると episode の中を移動し，下の段の黄色い端を drag すると trim します．

## 保存のしくみ

保存するまで，dataset には何も書き込みません．保存すると，編集後の dataset を保存先の隣に作ります．episode の削除と task の変更は LeRobot 自身の関数が行い，trim した部分は，data からも動画の file からも取り除きます．「保存」では元の dataset を隣の `_backup/` に移し，「名前を付けて保存」では元の dataset に触れません．途中で失敗しても，元の dataset はそのまま残ります．

episode を削除すると，それより後ろの episode の番号が詰まります．詳しくは [保存](https://tetsugo02.github.io/lazylerobot/ja/saving/) と [tool](https://tetsugo02.github.io/lazylerobot/ja/tools/) を見てください．

## 開発に参加する

不具合の報告，提案，pull request を歓迎します．[CONTRIBUTE.md](CONTRIBUTE.md)（英語）を見てください．

## 謝辞

dataset の形式と編集の関数は [LeRobot](https://github.com/huggingface/lerobot)，画面は [Textual](https://github.com/Textualize/textual)，動画は [PyAV](https://github.com/PyAV-Org/PyAV) を使っています．Kitty の Unicode placeholder で画像を描く方法は [pixcell](https://github.com/visionik/pixcell) に学びました．

## License

[Apache-2.0](LICENSE)
