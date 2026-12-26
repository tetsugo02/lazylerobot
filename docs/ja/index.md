# lazylerobot

**[LeRobot](https://github.com/huggingface/lerobot) の dataset を，terminal の中で整理する tool です．映像を見ながら trim し，失敗した episode を消せます．SSH 越しでも使えます．**

すべての camera の映像を関節の curve と並べて再生し，episode の両端を drag して trim し，失敗した episode を消して保存できます．browser も server も port の転送も要りません．手元の PC でも SSH 先でも，同じように動きます．

![episode の最初に映り込んだ手を，バーの端を drag して切り落とし，次の episode に削除の印を付けて，dataset を保存する様子](images/demo.gif)

LeRobot の team が公開している dataset です：[lerobot/svla_so100_stacking](https://huggingface.co/datasets/lerobot/svla_so100_stacking)（Apache-2.0）

```bash
uvx lazylerobot --demo
```

## できること

- **開く**：この PC にある dataset のほか，SSH 先の PC や Hugging Face Hub にあるものも開けます．
- **見る**：episode のすべての camera を，関節の curve と同期して表示します．
- **trim**：episode の最初と最後を切ります．encode し直すのは，切れ目の数 frame だけです．
- **旗**：始まりや終わりが悪い episode に旗を付け，あとで1つずつ，またはまとめて切ります．
- **絞り込み**：SQL の条件に合う episode だけを表示し，まとめて扱います．
- **削除と task の変更**：どちらも取り消せます．
- **merge と split**：ほかにも，公式の `lerobot-edit-dataset` の機能をすべて使えます．
- **確認**：保存した dataset を LeRobot で読み込んで元と比べ，元の dataset を backup として残します．

## できないこと

- 読めるのは v3.0 形式だけです．古い dataset は，先に LeRobot で変換してください．
- 切れるのは最初と最後だけです．episode の途中を抜くことと，1つの episode を2つに分けることはできません．
- 動くのは Linux と macOS です．Windows には対応していません．

## 次に読むページ

- [はじめに](get-started.md)：install して dataset を開く
- [見る・編集する](editing.md)：すべてのキーと mouse の動作
- [保存](saving.md)：保存するとき，data に何が起きるか
- [tool](tools.md)：merge，split など，dataset 全体の操作
- [terminal と SSH](terminals.md)：くっきりした映像，tmux，遅い回線

!!! note "注意"
    lazylerobot は独立した project です．Hugging Face や LeRobot の team の公式 tool ではありません．
