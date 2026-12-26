# 困ったとき

## camera が色つきの block で表示される

使っている terminal が，くっきりした映像に対応していると確認されていません．[terminal と SSH](terminals.md) を見てください．Ghostty や Kitty なのに block になる場合は，`allow-passthrough` を設定していない tmux の中や，editor の terminal のように画面を自分で描く program の中で動かしていないか確認してください．

## 動いている間，映像がぼやけたり，色数が減ったりする

回線が遅いので，動いている映像を小さくして送っています．止めるとくっきりします．window を小さくすると，滑らかになります．

## drag できない

tmux の中なら，`set -g mouse on` で mouse を有効にしてください．どの操作もキーだけでできます．

## 「Saving needs LeRobot」と出る

保存に必要な LeRobot が入っていません．[はじめに](get-started.md#install-it) の方法で，LeRobot と一緒に install してください．

## 「only v3.0 is supported」と出る

v3.0 形式ではない dataset です．LeRobot が入っている環境で v2.1 から変換し，それを開いてください．

```bash
python -m lerobot.scripts.convert_dataset_v21_to_v30 \
    --repo-id=me/my-dataset --root=path/to/my-dataset --push-to-hub=false
```

変換前の dataset は，隣に `my-dataset_old` として残ります．`--push-to-hub=false` を付けないと，LeRobot は Hugging Face Hub にある `me/my-dataset` も置き換えます．

## 「there is no dataset ... on the Hugging Face Hub, or it is private」と出る

名前は，Hub の page の address のうち，`huggingface.co/datasets/` に続く部分です（例：`lerobot/pusht`）．非公開の dataset を見るには，`hf auth login` で login するか，`HF_TOKEN` を設定してください．Hub は，非公開なのか存在しないのかを区別して教えません．

## 「the Hugging Face Hub cannot be reached」と出る

接続を確かめてから，別の frame か episode に移ってください．足りない部分をもう一度取りに行きます．mirror を使うときは，`HF_ENDPOINT` にその address を設定します．

## 「Not saved. The dataset is as it was.」と出る

保存できませんでした．dataset は元のままです．続く message に理由があります．詳しい記録は `~/.local/state/lazylerobot/save.log`（`$XDG_STATE_HOME` を設定していればその下）にあります．問題のない dataset で確認に失敗した場合は，[報告](https://github.com/tetsugo02/lazylerobot/issues) してください．

## 付けた印が消えた

印は，付けたときの dataset の状態と結び付いています．ほかの program が記録を足したり編集したりすると，同じ番号が別の episode を指すことがあるので，古い印は使いません．印は dataset の場所とも結び付いています．移動したり名前を変えたりした場合は，元に戻すとまた表示します．

## それ以外

`lazylerobot --demo` を試してください．同じ問題が起きるなら，[CONTRIBUTE.md](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md#report-a-bug)（英語）に沿って [issue](https://github.com/tetsugo02/lazylerobot/issues) を作ってください．
