# terminal と SSH

## くっきりした映像が出る terminal

| terminal | 映像 |
|---|---|
| [Ghostty](https://ghostty.org)，[Kitty](https://sw.kovidgoyal.net/kitty/) | くっきり |
| 24-bit color に対応したその他の terminal | 色つきの block |

くっきりした映像には，[Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/) と，その Unicode placeholder を使います．protocol には対応していても placeholder に対応していない terminal があるので，両方に対応していると分かっているものだけで使います．ほかの terminal で試すには，`--images kitty` を付けて起動します．camera の場所に見慣れない文字が並んだら，その terminal では使えません．

## SSH で使う

使い方は2つあります．どちらも，port の転送や server の起動は要りません．

### 手元で起動する { #from-here }

手元の PC で，path を付けずに起動します．最初に，dataset がどの PC にあるかを選びます．

```bash
lazylerobot
```

![この PC と，ssh が知っている PC の一覧](images/computers.png)

並ぶのは `~/.ssh/config` にある名前です．文字を入力すると絞り込めます．`user@host` のように，ssh が分かる書き方で直接入力することもできます．password や passphrase が必要なときは，ssh がいつもどおり尋ねます．つながったら，その PC の中で [dataset を探します](get-started.md#choose)．最初から指定することもできます．

```bash
lazylerobot robot-pc:path/to/dataset
lazylerobot robot-pc:                   # その PC の中で探し始める
```

送るのは，見ている episode の動画だけです．dataset にある動画をそのまま送り，手元の PC で表示します．そのため，回線が遅くても，動いている映像は元の画質のままです．一度見た episode に戻っても，送り直しません．届いた動画は，終了するまで memory に置くだけで，手元の disk には残しません．

保存など，dataset に対する操作は，dataset がある PC で行います．そのためには，その PC にも，LeRobot を含めて lazylerobot を [install](get-started.md#install-it) しておきます．version は手元と合うものにしてください．見るだけなら，その PC には何も要りません．保存の途中で接続が切れても，dataset は元のままです．最後の瞬間に切れたときだけは，どちらになったかを確かめるように伝えます．編集の印は，手元の PC に記録します．

### SSH 先で起動する

dataset がある PC に login して，そこで lazylerobot を起動します．手元に必要なのは terminal だけです．

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

この場合，どの PC かは尋ねません．映像は terminal を通して送るので，動きの滑らかさは回線の速さで変わります．間に合わない frame は飛ばし，再生の位置は常に実際の時間に合わせます．動いている映像の色数と解像度は，回線の速さを測りながら，滑らかに送れる範囲でなるべく高くします．解像度は半分より下げません．episode を切り替えた直後も，まずこの画質で表示します．止めると，camera ごとに順番に，元の画質で送り直します．

回線が遅いときは，window を小さくすると滑らかになります．

## tmux の中で使う

くっきりした映像を tmux に通す設定と，mouse を使う設定が必要です．tmux は 3.3 以上を使ってください．`~/.tmux.conf` に次の2行を加えます．

```bash
set -g allow-passthrough on
set -g mouse on
```

`tmux source-file ~/.tmux.conf` で読み直します．1行目がないと，色つきの block で表示します．

tmux の中では，回線の速さを，最初の映像を送るときに1回だけ測ります．そのあとで回線の速さが大きく変わったときは，lazylerobot を起動し直してください．
