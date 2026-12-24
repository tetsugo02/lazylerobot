# View and edit

Edits are only marks until you [save](saving.md). They are remembered when you quit, and shown
again when you open the same dataset, unless the dataset has changed or been moved since.

## Move through an episode

| Key | |
|---|---|
| ++space++ | play / pause |
| ++comma++ ++period++ or ++left++ ++right++ | one frame back / forward |
| ++shift+left++ ++shift+right++ or ++less-than++ ++greater-than++ | ten frames back / forward |
| ++home++ ++end++ | first / last frame that is kept |
| ++up++ ++down++ or ++k++ ++j++ | previous / next episode |

With the mouse, drag anywhere on the curves or on the upper line of the bar. The pictures follow.
You can leave the bar while you drag. Over the curves and the bar, the wheel moves one frame. Click
an episode in the list to open it.

Playing stops at the end of the kept part. When you start it on a frame that is cut off, it goes on
to the end of the episode.

## Trim

=== "Mouse"

    Drag a yellow end of the lower line of the bar. The pictures show the first or the last frame
    that is kept.

=== "Keys"

    Go to the first frame you want to keep and press ++i++. Go to the last one and press ++o++.

The line above the curves then says which frames are kept. The bar also says how many are trimmed,
when there is room. The part that is cut off turns grey in the curves.

For an exact cut, drag roughly, then step with ++comma++ and ++period++ and press ++i++ or ++o++.

++x++ undoes the trimming of the episode. An episode keeps at least two frames.

## Delete an episode

++d++ marks the episode for deletion. Press it again to keep the episode. At least one episode has
to stay.

## Change the task

++t++ asks for the new text. The tasks of the dataset are listed below it: choose one (++tab++ goes
to the list), or type another. The change is for this episode only.

++shift+t++ changes many episodes at once: those with the same task as this one, or all of them.

## Choose the curves

![The list of curves](images/curves.png)

++c++ opens the list. ++space++ chooses a curve, ++a++ chooses all of them, or none when all are
chosen, and ++enter++ closes the list.

At first you see the grippers, because they tell best where a grasp starts and ends. Without a
dimension that has `grip` in its name, it is the first six dimensions of the state.

Each curve is scaled to its own range in the episode. A curve that hardly moves is not blown up:
its scale covers at least a tenth of its range in the whole dataset. The number in the legend is
the value at the current frame, in the unit of the dataset.

## Undo

++u++ takes back the last step, in whichever episode it was. A drag is one step. The steps are
forgotten when you save or quit.

## Everything else

| Key | |
|---|---|
| ++ctrl+s++ | [save](saving.md): replace the dataset |
| ++w++ | [save as](saving.md): write a new dataset |
| ++m++ | [tools](tools.md) for the whole dataset |
| ++question-mark++ | help |
| ++q++ or ++ctrl+c++ | quit |
