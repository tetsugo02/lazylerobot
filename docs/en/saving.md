# Saving

Saving needs LeRobot. [Get started](get-started.md#install-it) says how to install it.

| | *Save* (++ctrl+s++) | *Save as* (++w++) |
|---|---|---|
| The edited dataset | takes the place of the original | goes where you say |
| The original | moves to `_backup/` beside it | stays where it is |

![The question before a dataset is replaced](images/save.png)

## What happens

```mermaid
flowchart LR
  A[Original] --> B[Build the result<br/>next to its destination]
  B --> C{Load with LeRobot<br/>and compare}
  C -->|the same| D[Put it in place]
  C -->|different| E[Throw it away]
```

1. **Delete.** LeRobot's `delete_episodes` writes a dataset without the marked episodes. When there
   are none, the dataset is copied.
2. **Change tasks.** LeRobot's `modify_tasks` does this.
3. **Trim.** Rows are dropped from the data, and the episode's window in the video file is
   narrowed. Timestamps, indices and the statistics of the numbers follow. No video is encoded
   again.
4. **Check.** Both datasets are loaded with LeRobot. The number and the length of the episodes are
   compared, and so is everything in the first and the last kept frame of each episode: pictures,
   state, action and task.
5. **Put in place.** Only now is anything moved. The original is never written to, and if a step
   fails it stays where it was, with your marks.

++escape++ cancels until the last step. This needs free space for a second copy of the dataset,
which is checked first. LeRobot also leaves copies of the data
tables, without the videos, in `~/.cache/huggingface/datasets/`. They are not deleted for you.

When saving is done, lazylerobot shows the new dataset, and the marks are gone. After *save as* the
original has no marks either.

## Good to know

**Episodes are renumbered.** After you delete episode 3, episode 4 becomes episode 3. Check what
refers to episodes by number, such as training configurations and notes. Trimming does not change
the numbers.

**LeRobot may encode a video file again** when several episodes share it and some of them are
deleted. The check then allows for the small difference.

**The statistics of pictures are kept** for trimmed episodes. LeRobot usually estimates them from a
sample of frames, and cutting the ends changes them little.

**Trimmed frames stay in the video file.** Nothing refers to them any more, but the file does not
get smaller.

**Other files may be left out.** When episodes are deleted, files that do not belong to the LeRobot
format are not carried over, nor is a `README.md`. Without a deletion, only `images/`,
`roboloom_spool/` and `.cache/` at the top of the dataset are left out. When saving is done, you see
what is missing from the top and from `meta/`, but not what was inside `data/` and `videos/`. If the
files come from a recorder, [a plugin](recorders.md) can keep them.

**Datasets in the Hugging Face cache** under `snapshots/` cannot be replaced. Use *save as*.

## Go back to the original

*Save* leaves the original as `_backup/<name>_<date>_<time>` beside the dataset. Move it back to
undo everything:

```bash
mv my-dataset my-dataset-edited
mv _backup/my-dataset_20260131_120000 my-dataset
```

Backups are not deleted for you. Remove them when you no longer need them.
