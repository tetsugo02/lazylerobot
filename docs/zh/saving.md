# 保存

保存需要 LeRobot。安装方法见[快速上手](get-started.md#install-it)。

| | 保存（++ctrl+s++） | 另存为（++w++） |
|---|---|---|
| 编辑后的数据集 | 取代原数据集 | 放到你指定的位置 |
| 原数据集 | 移到旁边的 `_backup/` | 留在原处 |

![替换数据集之前的确认](images/save.png)

## 保存的过程

```mermaid
flowchart LR
  A[原数据集] --> B[在目标位置旁边<br/>生成结果]
  B --> C{用 LeRobot 加载<br/>并与原数据集比对}
  C -->|一致| D[生效]
  C -->|不一致| E[丢弃]
```

1. **删除**：LeRobot 的 `delete_episodes` 写出一个不含已标记 episode 的数据集。如果没有要删除的 episode，则直接复制数据集。
2. **修改任务**：由 LeRobot 的 `modify_tasks` 完成。
3. **裁剪**：把剪掉的帧从数据和视频文件中移除。时间戳、索引和数值特征的统计信息也会相应更新。视频中保留的部分会原样复制，只有[切口处的几帧](#trimmed-frames)例外。
4. **检查**：用 LeRobot 加载两个数据集，比较 episode 的数量和长度，以及每个 episode 保留的第一帧和最后一帧的全部内容：画面、state、action 和任务。同时确认视频中没有不属于任何 episode 的帧。
5. **生效**：到这一步才会移动文件。原数据集始终不会被写入；如果某一步失败，它和你的标记都保持原样。

在最后一步之前，可以按 ++escape++ 取消。保存需要能再放下一份数据集的剩余空间，开始之前会先检查。另外，LeRobot 会在 `~/.cache/huggingface/datasets/` 中留下数据表的副本（不含视频），这些副本不会自动删除。

保存完成后，lazylerobot 会显示新的数据集，标记随之清除。“另存为”之后，原数据集的标记也会清除。

## 需要了解的事

**episode 会重新编号。** 删除 episode 3 之后，原来的 episode 4 就变成了 episode 3。请检查按编号引用 episode 的地方，例如训练配置和笔记。裁剪不会改变编号。

**LeRobot 可能会重新编码视频文件。** 这发生在多个 episode 共用一个视频文件、而其中一部分被删除的时候。此时的检查会容许微小的差异。

**裁剪后，图像的统计信息保持不变。** LeRobot 通常只用一部分帧来估算这些统计信息，剪掉两端对它们影响很小。

**切口处的帧可能会重新编码。** 视频中的大多数帧只记录与前面帧的差异，一直追溯到关键帧。如果保留的第一帧不是关键帧，从它到下一个关键帧之前的帧会按数据集的设置重新编码。使用 LeRobot 的默认设置时，只有 1 帧。如果无法得知原来的设置，整个视频文件都会重新编码。

**不属于 LeRobot 格式的文件可能不会保留。** 删除 episode 时，不属于 LeRobot 格式的文件以及 `README.md` 都不会带到新数据集中。没有删除时，只会略去数据集顶层的 `images/`、`roboloom_spool/` 和 `.cache/`。保存完成后，会列出顶层和 `meta/` 中缺少的内容，但不会列出 `data/` 和 `videos/` 内部的内容。如果这些文件来自录制工具，可以用[插件](recorders.md)保留它们。

**Hugging Face 缓存中 `snapshots/` 下的数据集不能被替换。** 请使用“另存为”。

## Hugging Face Hub 上的数据集 { #hub }

[从 Hub 打开](get-started.md#hub)的数据集不能被替换，请使用“另存为”。lazylerobot 会先把整个数据集下载到 LeRobot 存放下载内容的位置，下次不会重复下载。之后的过程与上面相同，在你自己的电脑上进行。

默认的保存位置是 `~/.cache/huggingface/lerobot/<名称>_edited`。LeRobot 会在这里按名称查找，所以可以直接用 `--dataset.repo_id=<名称>_edited` 训练，也可以用 `lazylerobot --repo-id <名称>_edited` 再次打开。要放到 Hub 上，请[上传](tools.md#upload)保存后的数据集。

## 被剪掉的帧 { #trimmed-frames }

被剪掉的部分不会留在保存后的数据集中，因此也不会被上传。移到 `_backup/` 的原数据集中仍然有这些帧。

!!! warning "用 lazylerobot 0.2.1 或更早版本裁剪过的数据集"
    这些版本只是把剪掉的帧隐藏起来。它们仍在视频文件中，任何拿到数据集的人都能看到，例如录制时从镜头前走过的人。

    要移除它们，请打开数据集，按 ++m++，选择 [Remove trimmed frames from the videos](tools.md#unused)。保存其他编辑时也会一并移除。

    如果已经上传过这样的数据集，只重新上传清理后的版本是不够的：Hugging Face Hub 会在仓库的历史中保留旧文件。请删除该仓库，再重新上传。别人已经下载的副本无法收回。

如果视频文件的结构与预期不同（例如帧率不固定），被剪掉的帧会留在其中。lazylerobot 会在保存之后和上传之前提示。

## 恢复原数据集

“保存”会把原数据集留在旁边的 `_backup/<名称>_<日期>_<时间>`。把它移回来就能恢复：

```bash
mv my-dataset my-dataset-edited
mv _backup/my-dataset_20260131_120000 my-dataset
```

备份不会自动删除，不再需要时请自行删除。
