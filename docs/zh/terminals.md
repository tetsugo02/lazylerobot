# 终端与 SSH

## 哪些终端能显示清晰画面

| 终端 | 画面 |
|---|---|
| [Ghostty](https://ghostty.org)、[Kitty](https://sw.kovidgoyal.net/kitty/) | 清晰 |
| 其他支持 24 位色的终端 | 彩色方块 |

清晰画面使用 [Kitty 图形协议](https://sw.kovidgoyal.net/kitty/graphics-protocol/)及其 Unicode 占位符。有些终端支持该协议，但不支持占位符，所以只在确认两者都支持的终端中使用。想在其他终端中尝试，可以加上 `--images kitty` 启动。如果相机的位置出现奇怪的字符，说明该终端不支持。

## 通过 SSH 使用

有两种方式。两种都不需要转发端口，也不需要启动服务器。

### 在自己的电脑上启动 { #from-here }

在自己的电脑上启动 lazylerobot，不带路径。它会先询问数据集在哪台电脑上：

```bash
lazylerobot
```

![这台电脑，以及 ssh 认识的电脑](images/computers.png)

列表中是 `~/.ssh/config` 里的名称。输入文字可以缩小范围，也可以直接输入 ssh 能理解的其他写法，例如 `user@host`。需要密码或密钥口令时，ssh 会照常询问。连接后，在那台电脑上[查找数据集](get-started.md#choose)。也可以在启动时直接指定：

```bash
lazylerobot robot-pc:path/to/dataset
lazylerobot robot-pc:                   # 在那台电脑上开始查找
```

只传输正在查看的 episode 的视频。视频按数据集中的原样传输，在自己的电脑上显示。因此即使连接较慢，播放时的画面也保持完整画质，回到看过的 episode 也不会重新传输。收到的内容只保存在内存中，直到退出，不会写入自己电脑的硬盘。

保存以及其他针对数据集的操作，都在存放数据集的那台电脑上进行。为此，那台电脑也需要[安装](get-started.md#install-it)带有 LeRobot 的 lazylerobot，并且版本要与自己电脑上的相配。只查看数据集时，那台电脑不需要安装任何东西。保存过程中连接断开时，数据集保持原样；只有恰好在最后一刻断开时，才会提示你去确认结果。编辑标记保存在自己的电脑上。

### 在另一台电脑上启动

登录到存放数据集的电脑，在那里启动 lazylerobot。本地只需要一个终端。

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

这时不会询问是哪台电脑。画面通过终端传输，所以流畅程度取决于连接速度。来不及传输的帧会被跳过，播放位置始终与实际时间一致。lazylerobot 会测量连接速度，在保证流畅的前提下，让移动中的画面尽量保留更多颜色和更高分辨率，但分辨率不会低于一半。切换 episode 时，也会先以这种画质显示。停下来后，会逐个相机以完整画质重新发送。

连接较慢时，缩小窗口会更流畅。

## 在 tmux 中使用

需要让清晰画面通过 tmux，并启用鼠标。tmux 的版本需要 3.3 或更高。在 `~/.tmux.conf` 中加入：

```bash
set -g allow-passthrough on
set -g mouse on
```

用 `tmux source-file ~/.tmux.conf` 重新加载。如果没有第一行，画面会显示为彩色方块。

在 tmux 中，lazylerobot 只在发送第一幅画面时测量一次连接速度。如果之后连接速度变化很大，请重新启动 lazylerobot。
