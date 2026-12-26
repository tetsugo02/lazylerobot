# 终端与 SSH

## 哪些终端能显示清晰画面

| 终端 | 画面 |
|---|---|
| [Ghostty](https://ghostty.org)、[Kitty](https://sw.kovidgoyal.net/kitty/) | 清晰 |
| 其他支持 24 位色的终端 | 彩色方块 |

清晰画面使用 [Kitty 图形协议](https://sw.kovidgoyal.net/kitty/graphics-protocol/)及其 Unicode 占位符。有些终端支持该协议，但不支持占位符，所以只在确认两者都支持的终端中使用。想在其他终端中尝试，可以加上 `--images kitty` 启动。如果相机的位置出现奇怪的字符，说明该终端不支持。

## 通过 SSH 使用

登录到存放数据集的机器，在那里启动 lazylerobot。不需要转发端口，本地只需要一个终端。

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

画面通过网络连接传输，所以流畅程度取决于连接速度。来不及传输的帧会被跳过，播放位置始终与实际时间一致。lazylerobot 会测量连接速度，在保证流畅的前提下，让移动中的画面尽量保留更多颜色和更高分辨率，但分辨率不会低于一半。切换 episode 时，也会先以这种画质显示。停下来后，会逐个相机以完整画质重新发送。

连接较慢时，缩小窗口会更流畅。

## 在 tmux 中使用

需要让清晰画面通过 tmux，并启用鼠标。tmux 的版本需要 3.3 或更高。在 `~/.tmux.conf` 中加入：

```bash
set -g allow-passthrough on
set -g mouse on
```

用 `tmux source-file ~/.tmux.conf` 重新加载。如果没有第一行，画面会显示为彩色方块。

在 tmux 中，lazylerobot 只在发送第一幅画面时测量一次连接速度。如果之后连接速度变化很大，请重新启动 lazylerobot。
