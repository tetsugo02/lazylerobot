# Get started

You need Linux or macOS, and [uv](https://docs.astral.sh/uv/). It gets Python 3.12 or newer for you
if it is missing.

## Try it

This opens a small synthetic dataset. It installs nothing permanently.

```bash
uvx lazylerobot --demo
```

Press ++space++ to play, drag the yellow ends of the bar at the bottom to trim, and press ++q++ to
quit. The synthetic dataset is deleted when you quit.

## Install it

=== "View and save"

    ```bash
    uv tool install "lazylerobot[lerobot]"
    ```

    This includes LeRobot and PyTorch, which take several gigabytes on Linux. They are used for
    saving only.

=== "View only"

    ```bash
    uv tool install lazylerobot
    ```

    You can look at datasets and mark edits. The marks are remembered, so you can add LeRobot and
    save later.

=== "Next to an existing LeRobot"

    ```bash
    uv pip install lazylerobot
    ```

    In an environment that has LeRobot 0.7 or newer with its `dataset` extra, saving works right
    away.

## Open a dataset

```bash
lazylerobot path/to/dataset
```

Name the directory that holds `meta/`, `data/` and `videos/`. The dataset has to be in the v3.0
format. LeRobot records to `~/.cache/huggingface/lerobot/` unless told otherwise.

### Or look for it first { #choose }

Without a path, lazylerobot starts with a screen on which you can look around and choose a dataset.
Before that, it asks whether it is on this computer or on [another one](terminals.md#from-here), unless
you have logged in with ssh:

```bash
lazylerobot
```

![Two commands, and the datasets that fit to what is written](images/open.png)

| You write | It does |
|---|---|
| the path of a dataset | open it |
| `cd folder`, or only the path of a folder | go there; `cd` alone goes to your home |
| `ls` or `ls folder` | list the folders; `●` marks a dataset |
| `pwd` | say where you are |

++tab++ completes a name. ++up++ and ++down++ move through the list, and ++enter++ takes the marked line.
Spaces need no quotes. ++esc++ clears the line, and leaves when it is empty. There are no other
commands, so you cannot change or delete anything here.

When you have seen enough of a dataset, ++q++ brings you back here to open another one, and ++esc++
from here to the choice of a computer. ++ctrl+c++ quits. After `lazylerobot path/to/dataset`, ++q++ quits as well.

## The screen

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
