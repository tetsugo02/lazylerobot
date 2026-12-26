# 疑难解答

## 相机画面显示为彩色方块

你的终端不在已确认能显示清晰画面的终端之列，请参阅[终端与 SSH](terminals.md)。如果使用的是 Ghostty 或 Kitty，请检查是否运行在没有设置 `allow-passthrough` 的 tmux 中，或者运行在自行绘制终端的程序中，例如编辑器内置的终端。

## 播放时画面模糊或颜色变少

连接较慢，所以移动中的画面会缩小后再传输。停下来就会变清晰。缩小窗口可以让画面更流畅。

## 无法拖动

在 tmux 中，请用 `set -g mouse on` 启用鼠标。所有操作也都可以用按键完成。

## 出现 “Saving needs LeRobot”

没有安装保存所需的 LeRobot。请按照[快速上手](get-started.md#install-it)中的方法，把 LeRobot 与 lazylerobot 一起安装。

## 出现 “only v3.0 is supported”

数据集不是 v3.0 格式。请在装有 LeRobot 的环境中从 v2.1 转换，然后再打开：

```bash
python -m lerobot.scripts.convert_dataset_v21_to_v30 \
    --repo-id=me/my-dataset --root=path/to/my-dataset --push-to-hub=false
```

转换前的数据集会保留在旁边，名为 `my-dataset_old`。如果不加 `--push-to-hub=false`，LeRobot 还会替换 Hugging Face Hub 上的 `me/my-dataset`。

## 出现 “there is no dataset ... on the Hugging Face Hub, or it is private”

名称是数据集页面网址中 `huggingface.co/datasets/` 后面的部分，例如 `lerobot/pusht`。要查看私有数据集，请用 `hf auth login` 登录，或者设置 `HF_TOKEN`。Hub 不会说明数据集是私有的还是不存在。

## 出现 “the Hugging Face Hub cannot be reached”

请检查网络连接，然后移动到另一帧或另一个 episode，缺少的部分会重新获取。如果使用镜像站，请把 `HF_ENDPOINT` 设为它的地址。

## 出现 “Not saved. The dataset is as it was.”

保存没有成功，数据集保持原样。后面的信息会说明原因。详细记录在 `~/.local/state/lazylerobot/save.log`；如果设置了 `$XDG_STATE_HOME`，则在该目录下。如果数据集本身没有问题，检查却失败了，请[告诉我们](https://github.com/tetsugo02/lazylerobot/issues)。

## 标记不见了

标记与当时的数据集状态相对应。如果数据集又被录制了新内容，或者被其他程序编辑过，编号可能已经指向别的 episode，所以旧标记会被忽略。标记也与数据集的位置相对应：如果移动或重命名了数据集，把它移回原处就能再次看到标记。

## 其他问题

请试试 `lazylerobot --demo`。如果问题依然存在，请按照 [CONTRIBUTE.md](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md#report-a-bug)（英文）的说明提交 [issue](https://github.com/tetsugo02/lazylerobot/issues)。
