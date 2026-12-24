# Get started

You need Linux or macOS, and [uv](https://docs.astral.sh/uv/). It gets Python 3.12 or newer for you
if it is missing.

## Try it

This opens a small synthetic dataset. It installs nothing permanently.

```bash
uvx --from git+https://github.com/tetsugo02/lazylerobot lazylerobot --demo
```

Press ++space++ to play, drag the yellow ends of the bar at the bottom to trim, and press ++q++ to
quit. The synthetic dataset is deleted when you quit.

## Install it

=== "View and save"

    ```bash
    uv tool install "lazylerobot[lerobot] @ git+https://github.com/tetsugo02/lazylerobot"
    ```

    This includes LeRobot and PyTorch, which take several gigabytes on Linux. They are used for
    saving only.

=== "View only"

    ```bash
    uv tool install git+https://github.com/tetsugo02/lazylerobot
    ```

    You can look at datasets and mark edits. The marks are remembered, so you can add LeRobot and
    save later.

=== "Next to an existing LeRobot"

    ```bash
    uv pip install git+https://github.com/tetsugo02/lazylerobot
    ```

    In an environment that has LeRobot 0.7 or newer with its `dataset` extra, saving works right
    away.

## Open a dataset

```bash
lazylerobot path/to/dataset
```

Name the directory that holds `meta/`, `data/` and `videos/`. The dataset has to be in the v3.0
format. LeRobot records to `~/.cache/huggingface/lerobot/` unless told otherwise.

![The screen: episodes on the left, two cameras, the curves and the bar](images/screen.png)

| Part | Shows |
|---|---|
| Left | the episodes, with their length and task |
| Top | all cameras at the current frame |
| Middle | the position, the kept part, the task, and the curves |
| Bottom | the bar: the position above, the kept part below |

Marks in the list of episodes: `✂` trimmed, `✗` to be deleted, `✎` other task. Only one is shown:
`✗` before `✂`, and `✂` before `✎`.

## Options

| Option | |
|---|---|
| `--demo` | open a synthetic dataset instead of your own |
| `--images auto` | decide by the terminal (the default) |
| `--images kitty` | sharp pictures, also in a terminal that is not known to show them |
| `--images blocks` | coloured blocks |
| `--version` | print the version |

Next: [View and edit](editing.md)
