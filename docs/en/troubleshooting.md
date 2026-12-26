# Troubleshooting

## The cameras are drawn as coloured blocks

Your terminal is not known to show sharp pictures. See [Terminals and SSH](terminals.md). In
Ghostty or Kitty, check that you are not inside tmux without `allow-passthrough`, or inside another
program that draws the terminal itself, such as the terminal of an editor.

## The pictures are blurred or have few colours while they move

The connection is slow, so moving pictures are sent smaller. They turn sharp when you stop. Make the
window smaller for a smoother picture.

## I cannot drag anything

In tmux, turn on the mouse with `set -g mouse on`. Everything also works with the keys.

## "Saving needs LeRobot"

Install LeRobot together with lazylerobot: see [Get started](get-started.md#install-it).

## "only v3.0 is supported"

Convert the dataset from v2.1 where LeRobot is installed, then open it:

```bash
python -m lerobot.scripts.convert_dataset_v21_to_v30 \
    --repo-id=me/my-dataset --root=path/to/my-dataset --push-to-hub=false
```

The old version is kept beside it as `my-dataset_old`. Without `--push-to-hub=false`, LeRobot also
replaces the dataset `me/my-dataset` on the Hugging Face Hub.

## "there is no dataset ... on the Hugging Face Hub, or it is private"

The name is what follows `huggingface.co/datasets/` in the address of its page, such as
`lerobot/pusht`. To see a private dataset, log in with `hf auth login`, or set `HF_TOKEN`: the Hub does
not say whether a dataset is private or does not exist.

## "the Hugging Face Hub cannot be reached"

Check your connection, then move on to another frame or episode: what is missing is asked for again. For
a mirror, set `HF_ENDPOINT` to its address.

## "Not saved. The dataset is as it was."

The message says what went wrong. The details are in `~/.local/state/lazylerobot/save.log`, or
under `$XDG_STATE_HOME` if you have set it. If the check failed on a dataset that is in order, please
[report it](https://github.com/tetsugo02/lazylerobot/issues).

## My marks are gone

Marks are kept for the dataset as it was. When it has been recorded into or edited by another
program, episode numbers may mean something else, so old marks are ignored. They also belong to the
place of the dataset: if you moved or renamed it, move it back to see them again.

## Something else

Try `lazylerobot --demo`. If the problem is there too, please open an
[issue](https://github.com/tetsugo02/lazylerobot/issues) and follow
[CONTRIBUTE.md](https://github.com/tetsugo02/lazylerobot/blob/main/CONTRIBUTE.md#report-a-bug).
