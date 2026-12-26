# lazylerobot

**Clean up [LeRobot](https://github.com/huggingface/lerobot) datasets in your terminal: watch, trim and delete bad
episodes, even over SSH.**

Watch every camera next to the joint curves, drag the ends of an episode to trim it, delete the
takes that went wrong, and save. There is no browser, no server and no port to forward: it works
the same on your own machine and over SSH.

![A hand is in the picture when an episode begins: dragging the end of the bar cuts it off. The next episode is marked for deletion, and the dataset is saved](images/demo.gif)

*A public dataset of the LeRobot team, [lerobot/svla_so100_stacking](https://huggingface.co/datasets/lerobot/svla_so100_stacking) (Apache-2.0)*

```bash
uvx lazylerobot --demo
```

## What it does

- **Opens** datasets on this computer, on another one over SSH, and on the Hugging Face Hub
- **Shows** all cameras of an episode in step with its joint curves
- **Trims** the start and the end of an episode and encodes no more than a few frames again
- **Flags** bad starts and ends, to trim them later one by one or all at once
- **Filters** the episodes with SQL, to work on just some of them
- **Deletes** episodes and **changes** their task, with undo
- **Merges** and **splits** datasets, and does all else that `lerobot-edit-dataset` can do
- **Checks** the saved dataset against the original with LeRobot, and keeps the original as a
  backup

## What it does not do

- It reads the v3.0 format only. Convert older datasets with LeRobot first.
- It cuts at the start and the end. It cannot take a part out of the middle of an episode, or make
  two episodes out of one.
- It runs on Linux and macOS. Windows is not supported.

## Where to go next

- [Get started](get-started.md): install it and open a dataset
- [View and edit](editing.md): every key and what the mouse does
- [Saving](saving.md): what happens to your data
- [Tools](tools.md): merge, split, and more for the whole dataset
- [Terminals and SSH](terminals.md): sharp pictures, tmux and slow connections

!!! note
    lazylerobot is an independent project. It is not affiliated with Hugging Face or the LeRobot
    team.
