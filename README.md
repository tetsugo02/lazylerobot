<p align="center">
  <img src="https://raw.githubusercontent.com/tetsugo02/lazylerobot/main/docs/shared/images/icon.svg" width="128" alt="lazylerobot: a sleepy white robot head on yellow">
</p>

<h1 align="center">lazylerobot</h1>

<p align="center">
  Clean up <a href="https://github.com/huggingface/lerobot">LeRobot</a> datasets in your terminal:<br>
  watch, trim and delete bad episodes, even over SSH.
</p>

<p align="center">
  <b>English</b> | <a href="https://github.com/tetsugo02/lazylerobot/blob/main/README.ja.md">日本語</a> | <a href="https://github.com/tetsugo02/lazylerobot/blob/main/README.zh-CN.md">简体中文</a>
  · Docs: <a href="https://tetsugo02.github.io/lazylerobot/en/">English</a> | <a href="https://tetsugo02.github.io/lazylerobot/ja/">日本語</a> | <a href="https://tetsugo02.github.io/lazylerobot/zh/">简体中文</a>
</p>

<p align="center">
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml/badge.svg?branch=main" alt="Tests"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/docs.yml"><img src="https://github.com/tetsugo02/lazylerobot/actions/workflows/docs.yml/badge.svg?branch=main" alt="Documentation"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.12.json" alt="Python 3.12"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.13.json" alt="Python 3.13"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/actions/workflows/test.yml"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tetsugo02/lazylerobot/badges/python-3.14.json" alt="Python 3.14"></a>
  <a href="https://github.com/tetsugo02/lazylerobot/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg" alt="License: Apache 2.0"></a>
</p>

![A hand is in the picture when an episode begins: dragging the end of the bar cuts it off. The next episode is marked for deletion, and the dataset is saved](https://raw.githubusercontent.com/tetsugo02/lazylerobot/main/docs/shared/images/demo.gif)

<p align="center"><sub>A public dataset of the LeRobot team, <a href="https://huggingface.co/datasets/lerobot/svla_so100_stacking">lerobot/svla_so100_stacking</a> (Apache-2.0)</sub></p>

Watch every camera next to the joint curves, drag the ends of an episode to trim it, delete the
takes that went wrong, and save. There is no browser, no server and no port to forward: it works
the same on your own machine and over SSH.

> This is an independent project. It is not affiliated with Hugging Face or the LeRobot team.

## Features

- **See what you cut.** All cameras play in step with the joint curves, as sharp pictures in
  Ghostty and Kitty and as coloured blocks elsewhere.
- **Trim with the mouse.** Drag the ends of the bar, or press `i` and `o`. As a
  rule, only a few frames next to a cut are encoded again: it is quick, and the rest stays as it was.
- **Flag now, trim later.** Go through all episodes once and flag bad starts and ends with a key.
  Then jump from flag to flag, or trim them all at once.
- **Filter with SQL.** Show only the episodes you are after, such as `seconds < 5 AND NOT deleted` or
  `label = 'success'`, and trim, mark or export all of them at once.
- **Delete, rename, undo.** Mark episodes for deletion, change their task, and take back any step.
- **Merge, split and more.** All operations of `lerobot-edit-dataset`: merge and split datasets,
  remove features, encode videos again, turn images into video, compute statistics, upload.
- **Safe to save.** The result is loaded with LeRobot and compared with the original before it is
  put in place, and the original is kept as a backup.
- **Made for SSH.** Open a dataset on another computer from your own: only the episode you look at is
  sent, and saving is done over there. Or start lazylerobot there: pictures adapt to the connection.
- **Straight from the Hub.** Open a dataset on the Hugging Face Hub by its name. Only what you look at
  is fetched, which takes seconds even for one with 95,000 episodes. It is downloaded when you save.

## Compared with LeRobot's own tools

LeRobot comes with tools for its datasets. This one lets you watch and edit in the same place:

| | Watch | Delete | Trim while you watch | Over SSH |
|---|---|---|---|---|
| [`lerobot-dataset-viz`](https://huggingface.co/docs/lerobot/using_dataset_tools) | ✓ one at a time | – | – | needs a port or a copy |
| [Web visualizer](https://huggingface.co/spaces/lerobot/visualize_dataset) | ✓ on the Hub | flags only | – | – |
| [`lerobot-edit-dataset`](https://huggingface.co/docs/lerobot/using_dataset_tools) | – | ✓ by number | – | ✓ |
| **lazylerobot** | ✓ | ✓ | ✓ | ✓ |

This is as of LeRobot 0.7.1. `lerobot-dataset-viz` shows one episode for each start, and the web
visualizer gives you a command that deletes what you have flagged. For some things the others are the
better choice: the web visualizer can replay the robot in 3D and analyses how it moves, and
`lerobot-edit-dataset` can be called from a script. Here, too, it is LeRobot's own functions that
delete the episodes.

## Quick start

You need Linux or macOS, and [uv](https://docs.astral.sh/uv/), which gets Python 3.12 or newer for
you if it is missing. Try it without installing anything, on a small synthetic dataset or on one of
the LeRobot team on the Hugging Face Hub:

```bash
uvx lazylerobot --demo
uvx lazylerobot --repo-id lerobot/svla_so100_stacking
```

Install it, with what saving needs (LeRobot and PyTorch, which are large):

```bash
uv tool install "lazylerobot[lerobot]"
lazylerobot path/to/dataset
```

`path/to/dataset` is the directory that holds `meta/`. The dataset has to be in the v3.0 format.
Leave `[lerobot]` out if you only want to look at datasets and mark edits.

Started as `lazylerobot`, without a path, it lets you look for a dataset first, with `cd`, `ls`, `pwd`
and `tab`. The dataset can also be on another computer that you reach with ssh:
`lazylerobot robot-pc:path/to/dataset`. And with `--repo-id somebody/something` you open one on the Hub,
or one of that name that LeRobot has recorded here.

## Keys

| Key | |
|---|---|
| `space` | play / pause |
| `,` `.` or `←` `→` | one frame; ten with `shift` |
| `↑` `↓` or `k` `j` | previous / next episode |
| `i` / `o` / `x` | trim everything before / after this frame / undo the trimming |
| `b` / `e` | flag a bad start / a bad end, and go on (`n` / `N`: to the flags) |
| `I` / `O` | trim the start / the end of many episodes at once |
| `/` / `D` | filter the episodes / mark all that are shown for deletion |
| `d` / `t` | mark for deletion / change the task (`T`: of many episodes) |
| `m` | tools: merge, split and more |
| `c` | choose the curves (`a`: all or none) |
| `u` | undo |
| `ctrl+s` / `w` | save / save as |
| `?` / `q` | help / quit, or choose another dataset if you started without a path |

With the mouse, drag on the curves or on the upper line of the bar to move through the episode,
and drag a yellow end of the lower line to trim.

## What saving does

Nothing is written to the dataset until you save. The edited dataset is then built next to its
destination: LeRobot's own functions delete episodes and change tasks, and what you
trim is taken out of the data and of the video files. *Save* moves the original to `_backup/`
beside it; *save as* leaves it alone. If anything fails, the original stays as it was.

Deleting episodes renumbers those after them.
More about [saving](https://tetsugo02.github.io/lazylerobot/en/saving/) and the
[tools](https://tetsugo02.github.io/lazylerobot/en/tools/).

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTE.md](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md).

## Thanks

[LeRobot](https://github.com/huggingface/lerobot) for the format and the editing functions,
[Textual](https://github.com/Textualize/textual) for the interface,
[PyAV](https://github.com/PyAV-Org/PyAV) for the video, and
[pixcell](https://github.com/visionik/pixcell) for showing how to draw pictures with Kitty's
Unicode placeholders.

## License

[Apache-2.0](https://github.com/tetsugo02/lazylerobot/blob/main/LICENSE)
