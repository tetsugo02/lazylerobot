# 工具（合并、拆分等）

按 ++m++ 打开针对整个数据集的工具。它们与官方的 `lerobot-edit-dataset` 命令功能相同，并且主要使用它的函数。需要安装 LeRobot，方法见[快速上手](get-started.md#install-it)。

| 工具 | 在 `lerobot-edit-dataset` 中的名称 | 结果 |
|---|---|---|
| [合并](#merge) | `merge` | 新的数据集 |
| [拆分](#split) | `split` | 多个新的数据集 |
| [删除特征](#remove-features) | `remove_feature` | 新的数据集，或替换原数据集 |
| [重新编码视频](#encode) | `reencode_videos` | 新的数据集，或替换原数据集 |
| [把图像转换为视频](#encode) | `convert_image_to_video` | 新的数据集 |
| [重新计算统计信息](#statistics) | `recompute_stats` | 新的数据集，或替换原数据集 |
| [从视频中移除被剪掉的帧](#unused) | | 新的数据集，或替换原数据集 |
| 数据集信息 | `info` | |
| [上传](#upload) | `--push_to_hub` | |

删除 episode 和修改任务（`delete_episodes`、`modify_tasks`）在[编辑](editing.md)界面中完成。

所有工具都有以下共同点：

- **先应用尚未保存的标记。** 如果不想应用，请先撤销。
- **检查结果。** 与[保存](saving.md)时一样，用 LeRobot 加载结果并与原数据集比对。替换原数据集时，原数据集会保留在 `_backup/` 中。
- **按 ++escape++ 可以取消。** 在结果生效之前取消，不会有任何改动。
- **Hub 上的数据集会先下载。** 与[保存](saving.md#hub)时一样。上传和 *Remove trimmed frames* 用于保存后的副本。

## 合并 { #merge }

![选择要加入的数据集](images/merge.png)

列表中是同一目录下的数据集。其他位置的数据集，可以在下方输入路径来添加。它们会按照你选择的顺序，接在当前打开的数据集之后。

只有帧率、机器人、特征（包括形状和名称）和视频编解码器都相同的数据集才能合并。对于不符合的数据集，列表中会说明原因。只有一方才有的特征，可以先[删除](#remove-features)；编解码器不同时，可以先把其中一个[重新编码](#encode)。

对于每个相机，如果视频的编码设置都相同，会打包成较大的文件；否则保留为单独的文件，因为直接拼接会破坏时间戳。

## 拆分 { #split }

![拆分为两部分](images/split.png)

为每一部分起一个名称，并写上比例或 episode 编号：

| 输入 | 结果 |
|---|---|
| `train 0.8, val 0.2` | 前 80% 和其余部分 |
| `train 80% val 10% test 10%` | 分成三部分 |
| `train 0-39, val 40-44 47` | 只包含这些 episode，其他的不包含在内 |

与 LeRobot 相同，比例按照 episode 的顺序分配，剩余的 episode 归入最后一部分。编号就是列表中显示的编号，即使有些 episode 被标记为删除也不变。

使用[筛选](editing.md#filter)时，显示的 episode 会作为一个部分自动填好。例如，可以这样得到只包含成功 episode 的数据集。

各部分会写入同一个目录，每一部分各占一个以其名称命名的子目录。当前打开的数据集不会改变。

## 删除特征 { #remove-features }

选择要删除的特征，例如某个相机或传感器。LeRobot 本身需要的特征（例如 `timestamp`）不会出现在列表中。

## 重新编码视频，或把图像转换为视频 { #encode }

| 项目 | 说明 |
|---|---|
| codec | 在你的机器上可用的编码器 |
| quality (crf) | 数值越小，画质越好，文件越大 |
| frames between keyframes | 设为 2 时随机访问很快，适合训练；数值越大，文件越小 |
| preset | 编码器自己的速度设置，例如 `8` 或 `slow` |
| files at the same time | 数值越大越快，占用的内存也越多 |

每次编码，画质都会略有损失。深度图不会重新编码。把图像转换为视频，适用于所有相机都以图像形式保存的数据集。

## 重新计算统计信息 { #statistics }

重新计算 `meta/stats.json`，策略用它来归一化输入。计算对象是所有数值特征。图像的统计信息保持不变：LeRobot 虽然有相应的选项，但目前还不起作用（0.7.1）。

只有在使用 `use_relative_actions` 训练时，才选择 “for actions relative to the state”。chunk size 必须与策略一致。

## 从视频中移除被剪掉的帧 { #unused }

[保存](saving.md#trimmed-frames)时，被剪掉的帧会从视频文件中移除。lazylerobot 0.2.1 及更早版本会把它们留在文件里，任何拿到数据集的人都能看到。这个工具用来清理以前裁剪过的数据集，并显示还有多少这样的帧。

## 上传 { #upload }

使用你已登录的账号，把数据集上传到 [Hugging Face Hub](https://huggingface.co/datasets)。如果还没有登录，请先登录：

```bash
hf auth login
```

- 新建的数据集默认是**私有**的（private）。
- 只上传 `data/`、`videos/` 和 `meta/`，不会上传目录中的其他文件。
- 如果同名的数据集已经存在，同名文件会被替换，其他文件会保留，公开或私有的设置不变。LeRobot 会重新生成它的说明页面。
- 许可证默认使用 LeRobot 的默认值 `apache-2.0`。如果不合适，请修改。
- 如果视频中还有[被剪掉的帧](#unused)，上传前会提示。

发送之前会再次确认。一旦公开并被他人下载，就无法收回了。
