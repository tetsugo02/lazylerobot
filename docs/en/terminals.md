# Terminals and SSH

## Which terminals show sharp pictures

| Terminal | Pictures |
|---|---|
| [Ghostty](https://ghostty.org), [Kitty](https://sw.kovidgoyal.net/kitty/) | sharp |
| others with 24-bit colour | coloured blocks |

Sharp pictures use the
[Kitty graphics protocol](https://sw.kovidgoyal.net/kitty/graphics-protocol/) with Unicode
placeholders. Some terminals have the protocol but not the placeholders, so only those known to have
both are trusted. To try another one, start with `--images kitty`. If you see odd characters in
place of the cameras, it does not work there.

## Over SSH

There are two ways. In both, there is no port to forward and no server to start.

### From your own computer { #from-here }

Start lazylerobot where you sit, without a path. It first asks on which computer the dataset is:

```bash
lazylerobot
```

![This computer, and those that ssh knows](images/computers.png)

The names are those in `~/.ssh/config`; write to find one, or write something else that ssh
understands, such as `user@host`. If ssh needs a password or a passphrase, it asks for it as usual.
Then [look for the dataset](get-started.md#choose) on that computer. You can also name it at once:

```bash
lazylerobot robot-pc:path/to/dataset
lazylerobot robot-pc:                   # begin to look around there
```

Only the videos of the episode you look at are sent, as they are in the dataset, and shown by your
own computer. So moving pictures have their full quality on slow connections, too, and going back
costs nothing. What has arrived is kept in memory until you quit, never on your disk.

Saving, and everything else that is done with a dataset, happens on the computer that has it. For
that, lazylerobot has to be [installed there](get-started.md#install-it) as well, with LeRobot, and
in a version that fits to yours. To look at datasets, nothing is needed there. If the connection
breaks while you save, the dataset is as it was; only if it breaks in the very last moment, you are
told to have a look. Your marks are remembered on your own computer.

### On the other computer

Log in and start lazylerobot there. Nothing has to be installed on your side but the terminal.

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

In such a shell it does not ask for a computer. Pictures are sent through the terminal, so how fast they move depends on it. Frames it has no time
for are skipped, and the position always follows real time. lazylerobot measures the connection, and
gives moving pictures as many colours and as high a resolution as it can carry smoothly, but never
less than half the resolution. This is also how another episode appears first. When you stop, the
picture is sent again in full quality, one camera after the other.

A smaller window helps on a slow connection.

## In tmux

Sharp pictures have to pass through tmux, which needs version 3.3 or newer, and the mouse has to be
turned on. Add this to `~/.tmux.conf`:

```bash
set -g allow-passthrough on
set -g mouse on
```

Reload it with `tmux source-file ~/.tmux.conf`. Without the first line you get coloured blocks.

In tmux, lazylerobot measures the connection only once, with the first picture. If it has become much
slower or faster since, start lazylerobot again.
