# lazylerobot

**在终端里查看和裁剪 [LeRobot](https://github.com/huggingface/lerobot) 数据集。**

一边播放所有相机的画面，一边对照关节曲线；拖动 episode 的两端进行裁剪，删掉失败的录制，然后保存。不需要浏览器，不需要服务器，也不用转发端口：在本机和通过 SSH 使用，体验完全一样。

![在 episode 中移动，拖动两端进行裁剪，并把另一个 episode 标记为删除](images/demo.gif)

```bash
uvx --from git+https://github.com/tetsugo02/lazylerobot lazylerobot --demo
```

## 能做什么

- **查看**：同步显示 episode 的所有相机画面和关节曲线
- **裁剪**：剪掉 episode 的开头和结尾，不重新编码视频
- **删除** episode、**修改**任务，都可以撤销
- **检查**：用 LeRobot 把保存结果与原数据集比对，并把原数据集保留为备份

## 不能做什么

- 只支持 v3.0 格式。旧格式的数据集请先用 LeRobot 转换。
- 只能剪掉开头和结尾，不能从 episode 中间剪掉一段，不能拆分 episode，也不能合并数据集。
- 支持 Linux 和 macOS，不支持 Windows。

## 接下来

- [快速上手](get-started.md)：安装并打开一个数据集
- [查看与编辑](editing.md)：所有按键和鼠标操作
- [保存](saving.md)：保存时你的数据会发生什么
- [终端与 SSH](terminals.md)：清晰画面、tmux 和慢速连接

!!! note "说明"
    lazylerobot 是一个独立项目，与 Hugging Face 及 LeRobot 团队没有隶属关系。
