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

## Flag now, trim later { #flags }

To clean a whole dataset, first go through all episodes and only flag what is wrong:

| Key | |
|---|---|
| ++b++ | the start is bad: flag it and go to the next episode |
| ++e++ | the end is bad: the same |
| ++n++ ++shift+n++ | next / previous flag |

The list shows `b` and `e` for the flags. Press the key again to remove one. For an episode with
both, press ++b++, ++k++ and ++e++.

++n++ then opens the flagged episodes one after the other, at the first frame for a bad start and at
the last one for a bad end. The flag is gone as soon as you decide with ++i++ or ++o++ or by dragging
that end, also when you keep all frames.

Flags are notes for yourself. Saving does nothing about them, but says how many are left, and they
stay with their episodes when those get new numbers. They are remembered when you quit.

## Trim many episodes at once { #many }

++shift+i++ cuts the same number of frames off the start of many episodes, and ++shift+o++ off the
end: those with a flag for that side, those with the same task as this one, or all. With a
[filter](#filter), those that are shown come first. Go to the first or the last frame you want to keep
before, and the number is filled in.

The number is counted from the end of the recording. What you have cut already stays cut, and
episodes that are too short are left alone. ++u++ takes back all of it.

## Filter the episodes { #filter }

++slash++ opens a line for a condition in SQL: the part that comes after `WHERE`. ++enter++ shows only
the episodes for which it holds, and ++escape++ shows all of them again.

| Condition | Shows |
|---|---|
| `seconds < 5 AND NOT deleted` | short episodes that are not marked for deletion |
| `task LIKE '%cube%'` | those with this text in their task, in upper or lower case |
| `label = 'failure' OR flagged` | those that failed, and those with a flag |
| `seconds < (SELECT avg(seconds) FROM episodes) / 2` | those shorter than half the average |
| `ORDER BY seconds` | all of them, the shortest first |

These columns are there:

| Column | |
|---|---|
| `episode` | the number |
| `task` | the task, as you see it in the list |
| `seconds` `frames` | the length of what is kept |
| `deleted` `trimmed` `new_task` | whether it is marked so |
| `flagged` `bad_start` `bad_end` | whether it has any [flag](#flags), or this one |
| `label` | how the recorder has judged it, such as `success`; `NULL` when it has not |

While you write, the right side says how many episodes fit, or what is wrong. ++right++ completes the
name of a column. To change the filter, press ++slash++ again.

With a filter on,

- the keys for the previous and next episode or flag go through the episodes that are shown;
- ++shift+d++ marks all of them for deletion. When all are marked, it takes the marks back;
- ++shift+i++, ++shift+o++ and ++shift+t++ offer them first;
- [Split](tools.md#split) is filled in with their numbers, which makes a new dataset of just those.

A filter only hides. **Saving and the tools are about the whole dataset, whatever is shown.** The list
stays as it is while you work, also when an episode does not fit any more. Press ++slash++ and
++enter++ to filter again. After saving, the same episodes are shown, with their new numbers.

## Delete an episode

++d++ marks the episode for deletion. Press it again to keep the episode. At least one episode has
to stay.

## Change the task

++t++ asks for the new text. The tasks of the dataset are listed below it: choose one (++tab++ goes
to the list), or type another. The change is for this episode only.

++shift+t++ changes many episodes at once: those with the same task as this one, all of them, or those
that a [filter](#filter) shows.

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
| ++q++ | quit, or [choose another dataset](get-started.md#choose) if you started without a path |
| ++ctrl+c++ | quit |
