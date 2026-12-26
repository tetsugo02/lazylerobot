# Tools

++m++ opens the tools for the whole dataset. They do what LeRobot's `lerobot-edit-dataset` command
does, and mostly with its functions. They need LeRobot: see [Get started](get-started.md#install-it).

| Tool | `lerobot-edit-dataset` | The result |
|---|---|---|
| [Merge](#merge) | `merge` | a new dataset |
| [Split](#split) | `split` | several new datasets |
| [Remove features](#remove-features) | `remove_feature` | a new dataset, or in place |
| [Encode the videos again](#encode) | `reencode_videos` | a new dataset, or in place |
| [Turn images into video](#encode) | `convert_image_to_video` | a new dataset |
| [Compute the statistics again](#statistics) | `recompute_stats` | a new dataset, or in place |
| [Remove trimmed frames from the videos](#unused) | | a new dataset, or in place |
| About this dataset | `info` | |
| [Upload](#upload) | `--push_to_hub` | |

Deleting episodes and changing tasks (`delete_episodes`, `modify_tasks`) are part of
[editing](editing.md).

What all of them have in common:

- **Your unsaved marks are applied first.** To leave them out, undo them before.
- **The result is checked** as when [saving](saving.md): it is loaded with LeRobot and compared with
  the original. *In place* keeps the original in `_backup/`.
- **++escape++ cancels** the work until the result is put in place. Nothing is changed then.
- **A dataset on the Hub is downloaded first**, as when [saving](saving.md#hub) it. Upload and *Remove
  trimmed frames* are for the copy that you have saved.

## Merge { #merge }

![Choosing the datasets to add](images/merge.png)

The list has the datasets in the same directory. Type the path of any other one below it. They are
added after the open dataset, in the order you choose them.

They need the same frame rate, robot and features, with the same shape and names, and the same video
codec. For those that do not fit, the list says why. [Remove features](#remove-features) that only
one of them has, and [encode](#encode) one of them again if the codecs differ.

Videos of each camera are packed into larger files when they were encoded with the same settings.
Otherwise they stay in separate files, because joining them would break their timing.

## Split { #split }

![Splitting into two parts](images/split.png)

Give each part a name, and either a share or episode numbers:

| You type | You get |
|---|---|
| `train 0.8, val 0.2` | the first 80% and the rest |
| `train 80% val 10% test 10%` | three parts |
| `train 0-39, val 40-44 47` | these episodes; the others are left out |

Shares are taken in the order of the episodes, as LeRobot does. The last part also gets what is left
over. Numbers are those you see in the list, also when some episodes are marked for deletion.

With a [filter](editing.md#filter), the episodes that are shown are filled in as one part. That is the
way to a dataset of just the successful episodes, for example.

The parts are written into one directory, each in a directory of its name. The open dataset is not
changed.

## Remove features { #remove-features }

Choose what to remove, such as a camera or a sensor. The features LeRobot itself needs, such as
`timestamp`, are not in the list.

## Encode the videos again, or turn images into video { #encode }

| Field | |
|---|---|
| codec | those that work on your machine |
| quality (crf) | less is better and larger |
| frames between keyframes | 2 makes random access fast, as training needs it; more makes smaller files |
| preset | the codec's own setting for speed, such as `8` or `slow` |
| files at the same time | more is faster and takes more memory |

Pictures lose a little quality each time they are encoded. Depth maps are not encoded again.
*Turn images into video* is for datasets whose cameras are all stored as images.

## Compute the statistics again { #statistics }

This is for `meta/stats.json`, with which policies normalise their input. It covers all numbers. The
statistics of pictures are kept: LeRobot has an option for them, but it does nothing yet (0.7.1).

Choose *for actions relative to the state* only if you train with `use_relative_actions`. The chunk
size has to be that of the policy.

## Remove trimmed frames from the videos { #unused }

[Saving](saving.md#trimmed-frames) takes trimmed frames out of the video files. lazylerobot 0.2.1 and
older left them in, where everyone who has the dataset can see them. This tool takes them out of a
dataset that was trimmed before. It says how many there are.

## Upload { #upload }

This uploads the dataset to the [Hugging Face Hub](https://huggingface.co/datasets), with the account
you are logged in to. If there is none, log in first:

```bash
hf auth login
```

- New datasets are **private** unless you say otherwise.
- Only `data/`, `videos/` and `meta/` are uploaded, not other files in the directory.
- If the name exists already, files of the same name are replaced, others stay, and it stays as
  private or public as it is. LeRobot writes a new page for it.
- The license is LeRobot's default, `apache-2.0`. Change it if that is not yours.
- If the videos still have [trimmed frames](#unused), you are warned before anything is sent.

You are asked once more before anything is sent. An upload cannot be taken back from those who have
downloaded it.
