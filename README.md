# lazylerobot

View and edit [LeRobot](https://github.com/huggingface/lerobot) datasets in your terminal.
Watch every camera next to the joint curves, drag the ends of an episode to trim it, delete
the takes that went wrong, and save. No browser, no server, no port forwarding: it works the
same on your own machine and over SSH.

![lazylerobot showing two cameras, joint curves and the scrub bar](docs/demo.gif)

*This is an independent project. It is not affiliated with Hugging Face or the LeRobot team.*

[日本語の説明](#日本語)

## Install

It is not on PyPI yet. From a checkout, with [uv](https://docs.astral.sh/uv/):

```bash
uv sync                     # viewing and marking edits
uv sync --extra lerobot     # saving too (installs LeRobot and PyTorch)

uv run lazylerobot --demo            # try it on a small synthetic dataset
uv run lazylerobot path/to/dataset   # the directory that holds meta/
```

Python 3.12 or newer, on Linux or macOS. Datasets must have the v3.0 format.

## Terminals

| Terminal | Pictures |
|---|---|
| [Ghostty](https://ghostty.org), [Kitty](https://sw.kovidgoyal.net/kitty/) | sharp |
| others with 24-bit colour | coloured blocks |

Run it on the machine that has the dataset. Over SSH the pictures are compressed, and moving
ones get a lower resolution when the connection is slow; they turn sharp when you stop.

- `--images blocks` or `--images kitty` overrides the choice.
- In tmux, sharp pictures need `set -g allow-passthrough on`, and the mouse needs
  `set -g mouse on`.

## Use

| Key | |
|---|---|
| `space` | play / pause |
| `,` `.` or `←` `→` | one frame; ten with `shift` |
| `home` `end` | ends of the kept part |
| `↑` `↓` or `k` `j` | other episode |
| `i` / `o` | trim everything before / after this frame |
| `x` | undo the trimming of this episode |
| `d` | mark the episode for deletion |
| `t` | change the task |
| `c` | choose the curves (`a`: all or none) |
| `u` | undo |
| `ctrl+s` / `w` | save / save as |
| `?` `q` | help, quit |

With the mouse, drag anywhere on the curves or on the upper line of the bar to move through
the episode. Drag a yellow end of the lower line to trim the start or the end. The wheel moves
one frame.

## What saving does

Nothing is written until you save; marks are remembered when you quit.

1. The edited dataset is built next to its destination. LeRobot's own `delete_episodes` and
   `modify_tasks` do the deleting and the tasks. Trimming is done here: it drops rows and
   narrows the episode's window in the video file, so no video is encoded again.
2. The result is loaded with LeRobot, and the first and last frame of every episode are
   compared with the original.
3. Only then is it put in place. *Save* moves the original to `_backup/` beside it; *save as*
   leaves the original alone. If anything fails, the original stays as it was.

Good to know:

- Deleting episodes renumbers those after them.
- When several episodes share a video file and some are deleted, LeRobot may encode that file
  again.
- The picture statistics of a trimmed episode are kept, not computed again.
- Files that are not part of the LeRobot format are listed after saving if they were left out.
  Those of [roboloom](src/lazylerobot/plugins/roboloom.py) are carried over; a recorder of your
  own can be supported with a small [plugin](src/lazylerobot/plugins/base.py).

## Develop

```bash
uv sync --extra lerobot --group cpu
uv run --no-sync pytest -n auto
uv run --no-sync mypy
uv run --no-sync ruff check
```

## 日本語

LeRobot の dataset（v3.0）を，端末の中で映像と関節の波形を見ながら編集するツールです．
ブラウザもサーバーも使わず，手元でも SSH 先でも同じように動きます．

- **見る**：全カメラの同期再生，関節の波形，マウスでドラッグできるバー
- **編集**：前後の切り落とし（動画は再エンコードしません），episode の削除，task の変更，取り消し
- **保存**：LeRobot で読み直して元と照合してから確定します．上書き保存では，元を `_backup/` に残します

Ghostty と Kitty では映像がくっきり表示され，それ以外では色つきのブロックで表示されます．
保存には LeRobot が必要です（`uv sync --extra lerobot`）．

## License

Apache-2.0
