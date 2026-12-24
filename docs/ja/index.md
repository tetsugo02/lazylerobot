# lazylerobot

**[LeRobot](https://github.com/huggingface/lerobot) の dataset を，terminal の中で見て trim する tool です．**

すべての camera の映像を関節の curve と並べて再生し，episode の両端を drag して trim し，失敗した episode を消して保存できます．browser も server も port の転送も要りません．手元の PC でも SSH 先でも，同じように動きます．

![episode の中を移動し，両端を drag して trim し，別の episode に削除の印を付ける様子](images/demo.gif)

```bash
uvx --from git+https://github.com/tetsugo02/lazylerobot lazylerobot --demo
```

## できること

- **見る**：episode のすべての camera を，関節の curve と同期して表示します．
- **trim**：動画を encode し直さずに，episode の最初と最後を切ります．
- **削除と task の変更**：どちらも取り消せます．
- **確認**：保存した dataset を LeRobot で読み込んで元と比べ，元の dataset を backup として残します．

## できないこと

- 読めるのは v3.0 形式だけです．古い dataset は，先に LeRobot で変換してください．
- 切れるのは最初と最後だけです．episode の途中を抜くこと，episode の分割，dataset の結合はできません．
- 動くのは Linux と macOS です．Windows には対応していません．

## 次に読むページ

- [はじめに](get-started.md)：install して dataset を開く
- [見る・編集する](editing.md)：すべてのキーと mouse の動作
- [保存](saving.md)：保存するとき，data に何が起きるか
- [terminal と SSH](terminals.md)：くっきりした映像，tmux，遅い回線

!!! note "注意"
    lazylerobot は独立した project です．Hugging Face や LeRobot の team の公式 tool ではありません．
