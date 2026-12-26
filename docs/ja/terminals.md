# terminal と SSH

## くっきりした映像が出る terminal

| terminal | 映像 |
|---|---|
| [Ghostty](https://ghostty.org)，[Kitty](https://sw.kovidgoyal.net/kitty/) | くっきり |
| 24-bit color に対応したその他の terminal | 色つきの block |

くっきりした映像には，[Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/) と，その Unicode placeholder を使います．protocol には対応していても placeholder に対応していない terminal があるので，両方に対応していると分かっているものだけで使います．ほかの terminal で試すには，`--images kitty` を付けて起動します．camera の場所に見慣れない文字が並んだら，その terminal では使えません．

## SSH で使う

dataset がある machine に login して，そこで lazylerobot を起動します．port の転送は要りません．手元に必要なのは terminal だけです．

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

映像は回線を通って届くので，動きの滑らかさは回線の速さで変わります．間に合わない frame は飛ばし，再生の位置は常に実際の時間に合わせます．動いている映像の色数と解像度は，回線の速さを測りながら，滑らかに送れる範囲でなるべく高くします．解像度は半分より下げません．episode を切り替えた直後も，まずこの画質で表示します．止めると，camera ごとに順番に，元の画質で送り直します．

回線が遅いときは，window を小さくすると滑らかになります．

## tmux の中で使う

くっきりした映像を tmux に通す設定と，mouse を使う設定が必要です．tmux は 3.3 以上を使ってください．`~/.tmux.conf` に次の2行を加えます．

```bash
set -g allow-passthrough on
set -g mouse on
```

`tmux source-file ~/.tmux.conf` で読み直します．1行目がないと，色つきの block で表示します．

tmux の中では，回線の速さを，最初の映像を送るときに1回だけ測ります．そのあとで回線の速さが大きく変わったときは，lazylerobot を起動し直してください．
