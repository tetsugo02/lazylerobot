# lazylerobot

**在终端里整理 [LeRobot](https://github.com/huggingface/lerobot) 数据集：边看边裁剪，删掉录坏的 episode，通过 SSH 也能用。**

一边播放所有相机的画面，一边对照关节曲线；拖动 episode 的两端进行裁剪，删掉失败的录制，然后保存。不需要浏览器，不需要服务器，也不用转发端口：在本机和通过 SSH 使用，体验完全一样。

![拖动进度条的一端，剪掉 episode 开头入镜的手；把下一个 episode 标记为删除，然后保存数据集](images/demo.gif)

LeRobot 团队公开的数据集：[lerobot/svla_so100_stacking](https://huggingface.co/datasets/lerobot/svla_so100_stacking)（Apache-2.0）

```bash
uvx lazylerobot --demo
```

## 能做什么

- **打开**这台电脑上的数据集，也能打开另一台电脑（通过 SSH）和 Hugging Face Hub 上的数据集
- **查看**：同步显示 episode 的所有相机画面和关节曲线
- **裁剪**：剪掉 episode 的开头和结尾，最多只重新编码切口处的几帧
- **标记**：标出有问题的开头和结尾，之后逐个或一次全部裁剪
- **筛选**：用 SQL 条件只显示一部分 episode，并一起处理
- **删除** episode、**修改**任务，都可以撤销
- **合并**和**拆分**数据集，并支持官方 `lerobot-edit-dataset` 的全部功能
- **检查**：用 LeRobot 把保存结果与原数据集比对，并把原数据集保留为备份

## 不能做什么

- 只支持 v3.0 格式。旧格式的数据集请先用 LeRobot 转换。
- 只能剪掉开头和结尾，不能从 episode 中间剪掉一段，也不能把一个 episode 拆成两个。
- 支持 Linux 和 macOS，不支持 Windows。

## 接下来

- [快速上手](get-started.md)：安装并打开一个数据集
- [查看与编辑](editing.md)：所有按键和鼠标操作
- [保存](saving.md)：保存时你的数据会发生什么
- [工具](tools.md)：合并、拆分等针对整个数据集的操作
- [终端与 SSH](terminals.md)：清晰画面、tmux 和慢速连接

!!! note "说明"
    lazylerobot 是一个独立项目，与 Hugging Face 及 LeRobot 团队没有隶属关系。
