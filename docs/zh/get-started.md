# 快速上手

需要 Linux 或 macOS，以及 [uv](https://docs.astral.sh/uv/)。如果没有 Python 3.12 或更高版本，uv 会自动准备。

## 先试一下

下面的命令会打开一个小型合成数据集，不会永久安装任何东西。

```bash
uvx lazylerobot --demo
```

按 ++space++ 播放，拖动底部进度条的黄色端点进行裁剪，按 ++q++ 退出。退出后，合成数据集会被删除。

也可以打开 [Hugging Face Hub](#hub) 上真实机器人的数据集：

```bash
uvx lazylerobot --repo-id lerobot/svla_so100_stacking
```

## 安装 { #install-it }

=== "查看并保存"

    ```bash
    uv tool install "lazylerobot[lerobot]"
    ```

    会一并安装 LeRobot 和 PyTorch，在 Linux 上需要数 GB 空间。它们只在保存时使用。

=== "只查看"

    ```bash
    uv tool install lazylerobot
    ```

    可以查看数据集和标记修改。标记会被记住，以后装上 LeRobot 就能保存。

=== "装进已有的 LeRobot 环境"

    ```bash
    uv pip install lazylerobot
    ```

    如果环境中已有 LeRobot 0.7 或更高版本，并且带有 `dataset` extra，就可以直接保存。

## 打开数据集

```bash
lazylerobot path/to/dataset
```

指定包含 `meta/`、`data/` 和 `videos/` 的目录。数据集必须是 v3.0 格式。如果没有另外指定，LeRobot 会录制到 `~/.cache/huggingface/lerobot/`。

### 启动后再查找 { #choose }

不带路径启动时，会先显示一个用来查找和选择数据集的界面。在此之前，会询问数据集在这台电脑上还是在[另一台电脑](terminals.md#from-here)上；如果是用 ssh 登录的，则不会询问：

```bash
lazylerobot
```

![两条命令，以及与输入相符的数据集](images/open.png)

| 输入 | 作用 |
|---|---|
| 数据集的路径 | 打开它 |
| `cd folder`，或只输入文件夹的路径 | 进入该文件夹；只输入 `cd` 则回到主目录 |
| `ls`、`ls folder` | 列出文件夹；`●` 表示数据集 |
| `pwd` | 显示当前位置 |

按 ++tab++ 补全名称。用 ++up++ ++down++ 在列表中移动，按 ++enter++ 选择当前行。名称中的空格不需要引号。按 ++esc++ 清空输入；如果没有输入，则回到上一个界面或退出。这里没有其他命令，因此不会更改或删除任何东西。

看完一个数据集后，按 ++q++ 回到这个界面，可以打开另一个。按 ++ctrl+c++ 退出。如果用 `lazylerobot path/to/dataset` 启动，++q++ 也会直接退出。

### 从 Hugging Face Hub 打开 { #hub }

指定数据集在 Hub 上的名称：

```bash
lazylerobot --repo-id lerobot/svla_so100_stacking
```

只读取正在查看的 episode，并且只放在内存里。所以大型数据集也能很快打开，不会在硬盘上留下任何东西。标记会一直保留，直到有人上传新版本。[保存](saving.md#hub)时会下载整个数据集。

如果 `~/.cache/huggingface/lerobot/` 中已有同名的数据集，就会打开那一个，这与 LeRobot 的做法相同。LeRobot 录制的数据集也在这里，所以可以用同样的方法打开自己的录制。新版 LeRobot 会在名称后加上日期和时间：`--repo-id me/my-dataset_20260131_120000`。

要查看私有数据集，请先用 `hf auth login` 登录一次，或者设置 `HF_TOKEN`。如果数据集的页面要求接受使用条款，请先在页面上接受。镜像站可以用 `HF_ENDPOINT` 指定。

## 界面

![界面：左侧是 episode 列表，右侧是两个相机、曲线和进度条](images/screen.png)

| 位置 | 显示内容 |
|---|---|
| 左侧 | episode 列表，包括时长和任务 |
| 上方 | 当前帧的所有相机画面 |
| 中间 | 当前位置、保留的范围、任务，以及曲线 |
| 下方 | 进度条：上面一行是当前位置，下面一行是保留的范围 |

episode 列表中的标记：`✂` 表示已裁剪，`✗` 表示将被删除，`✎` 表示任务已修改。只显示一个标记，优先顺序为 `✗`、`✂`、`✎`。

## 选项

| 选项 | 作用 |
|---|---|
| `--repo-id NAME` | 用 [Hugging Face Hub](#hub) 上的名称打开数据集 |
| `--demo` | 打开合成数据集，而不是你自己的数据集 |
| `--images auto` | 根据终端自动决定（默认） |
| `--images kitty` | 显示清晰画面，即使不确定终端是否支持 |
| `--images blocks` | 显示彩色方块 |
| `--version` | 显示版本 |

下一步：[查看与编辑](editing.md)
