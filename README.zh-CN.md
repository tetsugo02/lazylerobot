<p align="center">
  <img src="docs/shared/images/icon.svg" width="128" alt="lazylerobot：黄色背景上一个睡眼惺忪的白色机器人头像">
</p>

<h1 align="center">lazylerobot</h1>

<p align="center">
  在终端里整理 <a href="https://github.com/huggingface/lerobot">LeRobot</a> 数据集：<br>
  边看边裁剪，删掉录坏的 episode，通过 SSH 也能用。
</p>

<p align="center">
  <a href="README.md">English</a> | <a href="README.ja.md">日本語</a> | <b>简体中文</b>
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

![拖动进度条的一端，剪掉 episode 开头入镜的手；把下一个 episode 标记为删除，然后保存数据集](docs/shared/images/demo.gif)

<p align="center"><sub>LeRobot 团队公开的数据集：<a href="https://huggingface.co/datasets/lerobot/svla_so100_stacking">lerobot/svla_so100_stacking</a>（Apache-2.0）</sub></p>

一边播放所有相机的画面，一边对照关节曲线；拖动 episode 的两端进行裁剪，删掉失败的录制，然后保存。不需要浏览器，不需要服务器，也不用转发端口：在本机和通过 SSH 使用，体验完全一样。

> 这是一个独立项目，与 Hugging Face 及 LeRobot 团队没有隶属关系。

## 特点

- **边看边剪**：所有相机与关节曲线同步播放。在 Ghostty 和 Kitty 中显示清晰的画面，在其他终端中显示彩色方块。
- **用鼠标裁剪**：拖动进度条的两端，或者按 `i` 和 `o`。只有切口处的几帧可能重新编码，所以裁剪很快，其余部分的画质不变。
- **先标记，后裁剪**：先浏览一遍所有 episode，用一个按键标出有问题的开头和结尾。之后在标记间跳转逐个裁剪，或一次全部剪掉。
- **用 SQL 筛选**：只显示符合条件的 episode，例如 `seconds < 5 AND NOT deleted` 或 `label = 'success'`，并一次裁剪、标记或导出它们。
- **删除、改任务、撤销**：可以把 episode 标记为删除，修改它的任务描述，每一步都能撤销。
- **合并、拆分等**：支持官方 `lerobot-edit-dataset` 的全部功能：合并和拆分数据集、删除特征、重新编码视频、把图像转换为视频、重新计算统计信息、上传。
- **放心保存**：保存结果会先用 LeRobot 加载，并与原数据集比对，确认无误才会生效；原数据集会作为备份保留。
- **为 SSH 而设计**：可以在自己的电脑上打开另一台电脑里的数据集，只传输正在查看的 episode，保存则在那台电脑上进行。也可以在那台电脑上启动，画面会随连接速度自动调整。
- **直接打开 Hub 上的数据集**：用名称就能打开 Hugging Face Hub 上的数据集。只读取正在查看的部分，即使有 9.5 万个 episode，几秒钟就能打开；保存时才会下载。

## 与官方工具的区别

LeRobot 自带了处理数据集的工具。lazylerobot 让你在同一个界面里边看边改：

| | 观看画面 | 删除 | 边看边裁剪 | 通过 SSH |
|---|---|---|---|---|
| [`lerobot-dataset-viz`](https://huggingface.co/docs/lerobot/using_dataset_tools) | ✓ 每次启动只看一个 episode | – | – | 需要开放端口，或复制文件 |
| [网页版 visualizer](https://huggingface.co/spaces/lerobot/visualize_dataset) | ✓ Hub 上的数据集 | 只做标记 | – | – |
| [`lerobot-edit-dataset`](https://huggingface.co/docs/lerobot/using_dataset_tools) | – | ✓ 按编号指定 | – | ✓ |
| **lazylerobot** | ✓ | ✓ | ✓ | ✓ |

以上是 LeRobot 0.7.1 时的情况。网页版 visualizer 会给出删除已标记 episode 的命令，需要自己运行。有些事更适合用官方工具：网页版 visualizer 可以用 3D 回放机器人并分析动作，`lerobot-edit-dataset` 适合在脚本中批量处理。lazylerobot 删除 episode 时，用的也是 LeRobot 自己的函数。

## 快速开始

需要 Linux 或 macOS，以及 [uv](https://docs.astral.sh/uv/)。如果没有 Python 3.12 或更高版本，uv 会自动准备。无需安装，先用一个小型合成数据集，或者 Hugging Face Hub 上 LeRobot 团队的数据集试试：

```bash
uvx lazylerobot --demo
uvx lazylerobot --repo-id lerobot/svla_so100_stacking
```

安装时一并装上保存所需的组件（LeRobot 和 PyTorch，体积较大）：

```bash
uv tool install "lazylerobot[lerobot]"
lazylerobot path/to/dataset
```

`path/to/dataset` 是包含 `meta/` 的目录。数据集必须是 v3.0 格式。如果只想查看数据集和标记修改，可以去掉 `[lerobot]`。

不带路径，只用 `lazylerobot` 启动时，可以先用 `cd`、`ls`、`pwd` 和 `tab` 补全查找数据集，再打开它。数据集也可以在另一台能用 ssh 连接的电脑上：`lazylerobot robot-pc:path/to/dataset`。加上 `--repo-id somebody/something`，可以打开 Hub 上的数据集，或者 LeRobot 用这个名称在本机录制的数据集。

## 按键

| 按键 | 作用 |
|---|---|
| `space` | 播放 / 暂停 |
| `,` `.` 或 `←` `→` | 移动 1 帧；同时按 `shift` 移动 10 帧 |
| `↑` `↓` 或 `k` `j` | 上一个 / 下一个 episode |
| `i` / `o` / `x` | 剪掉当前帧之前的部分 / 剪掉之后的部分 / 取消裁剪 |
| `b` / `e` | 标记开头 / 结尾有问题并前往下一个（`n` / `N`：在标记间跳转） |
| `I` / `O` | 一次剪掉多个 episode 的开头 / 结尾 |
| `/` / `D` | 筛选 episode / 把显示的全部标记为删除 |
| `d` / `t` | 标记为删除 / 修改任务（`T`：批量修改） |
| `m` | 工具：合并、拆分等 |
| `c` | 选择要显示的曲线（`a`：全选 / 全不选） |
| `u` | 撤销 |
| `ctrl+s` / `w` | 保存 / 另存为 |
| `?` / `q` | 帮助 / 退出（如果启动时没有指定路径，则选择另一个数据集） |

用鼠标在曲线上或进度条的上面一行拖动，可以在 episode 中移动；拖动下面一行的黄色端点，可以裁剪。

## 保存时会发生什么

在你保存之前，数据集不会有任何改动。保存时，会先在目标位置旁边生成编辑后的数据集：删除 episode 和修改任务由 LeRobot 自己的函数完成，被剪掉的部分会从数据和视频文件中移除。“保存”会把原数据集移到旁边的 `_backup/`，“另存为”不会动它。如果中途失败，原数据集保持原样。

删除 episode 后，它后面的 episode 会重新编号。进一步了解[保存](https://tetsugo02.github.io/lazylerobot/zh/saving/)和[工具](https://tetsugo02.github.io/lazylerobot/zh/tools/)。

## 参与贡献

欢迎报告问题、提出想法和提交 pull request。请参阅 [CONTRIBUTE.md](CONTRIBUTE.md)（英文）。

## 致谢

感谢 [LeRobot](https://github.com/huggingface/lerobot) 提供数据集格式和编辑函数，[Textual](https://github.com/Textualize/textual) 提供界面框架，[PyAV](https://github.com/PyAV-Org/PyAV) 提供视频处理，以及 [pixcell](https://github.com/visionik/pixcell) 展示了如何用 Kitty 的 Unicode 占位符绘制图片。

## 许可证

[Apache-2.0](LICENSE)
