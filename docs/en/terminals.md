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

Log in and start lazylerobot on the machine that has the dataset. There is no port to forward, and
nothing to install on your side but the terminal.

```bash
ssh robot-pc
lazylerobot path/to/dataset
```

Pictures are sent through the connection, so how fast they move depends on it. Frames it has no time
for are skipped, and the position always follows real time. When sharp pictures take long to arrive,
they first get fewer colours, then a lower resolution, but never less than half. When you stop, the
picture is sent again in full quality.

A smaller window helps on a slow connection.

## In tmux

Sharp pictures have to pass through tmux, which needs version 3.3 or newer, and the mouse has to be
turned on. Add this to `~/.tmux.conf`:

```bash
set -g allow-passthrough on
set -g mouse on
```

Reload it with `tmux source-file ~/.tmux.conf`. Without the first line you get coloured blocks.
