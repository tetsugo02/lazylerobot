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
