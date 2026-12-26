# Contributing to lazylerobot

Thank you for helping. Bug reports, ideas, translations and code are all welcome. Everyone who takes
part is expected to follow the [code of conduct](CODE_OF_CONDUCT.md). Please report vulnerabilities
[privately](SECURITY.md).

## Report a bug

Open an [issue](https://github.com/tetsugo02/lazylerobot/issues) with

- what you did, what you expected and what happened;
- the output of `lazylerobot --version`;
- your terminal and its version, whether you use SSH or tmux, and whether `--images blocks`
  changes anything;
- for a problem with saving, the message and the end of
  `~/.local/state/lazylerobot/save.log`.

If you can, show the problem with `lazylerobot --demo`. Please do not attach a dataset you are
not free to share.

## Set up

You need [uv](https://docs.astral.sh/uv/) and Git. It takes care of Python and the dependencies.

```bash
git clone https://github.com/tetsugo02/lazylerobot.git
cd lazylerobot
uv sync --extra lerobot --group cpu    # with LeRobot and a CPU build of PyTorch
uv run --no-sync lazylerobot --demo
```

`uv sync` alone leaves LeRobot out. Everything but saving works, and the tests that need LeRobot
are skipped.

## Check your change

```bash
uv run --no-sync ruff format
uv run --no-sync ruff check
uv run --no-sync mypy
uv run --no-sync pytest -n auto
```

GitHub Actions does the same for a pull request, on Python 3.12, if it changes anything that the
tests depend on. A pull request that makes a release or changes the dependencies also gets Python
3.13 and 3.14, macOS, a run without LeRobot, and some small datasets of the LeRobot team. All of that
also runs once a week. To run it for another branch: `gh workflow run test.yml --ref <branch>`.

No test needs a network: there are stand-ins for ssh (`tests/far_ssh.py`) and for the Hugging Face Hub
(`tests/far_hub.py`).

For a first look, `LAZYLEROBOT_QUICK=1` leaves out one of two layouts of the files, as for an ordinary
pull request.

To try the datasets of the LeRobot team yourself, which downloads about 100 MB:
`LAZYLEROBOT_ONLINE=1 uv run --no-sync pytest tests/test_official.py`.

The tests drive the program without a terminal. They cannot tell whether a picture looks right,
so for changes to what is drawn, also look at it in Ghostty or Kitty, and with `--images blocks`.

## Where things are

| Path in `src/lazylerobot/` | |
|---|---|
| `dataset/` | reads the v3.0 format, without LeRobot |
| `edit/` | staged edits and undo, filters, trimming, operations on whole datasets, saving and checking |
| `backends/` | the only place that calls LeRobot |
| `media/` | decodes and cuts video, talks to the terminal |
| `remote/` | reads datasets on other computers through ssh, and on the Hugging Face Hub |
| `tui/` | the screen, built with Textual |
| `plugins/` | keep the files of a recorder in step with an edited dataset |
| `demo.py` | the synthetic dataset for `--demo` and the tests |

Some rules keep it that way:

- **Never write to the source dataset.** Build the result elsewhere, check it, then put it in
  place. A failure at any point leaves the original as it was, and a test proves it.
- **What is on another computer stays there.** `RemotePath` can only be read. Work on such a dataset is
  done by `edit/worker.py` over there. If the two no longer understand each other after a change,
  raise `PROTOCOL` in it. One on the Hub is downloaded for that, and the work is done here.
- **Viewing must work without LeRobot and PyTorch.** Import them only in `backends/`, inside
  functions.
- **Type hints everywhere.** `mypy` runs in strict mode.
- **No recordings of your own in the repository.** Use `demo.py` for tests and pictures. What shows a
  real robot, such as the demo in the README, comes from a public dataset whose license allows it. Name
  both in `NOTICE`.

## Documentation

The documentation is built with [Zensical](https://zensical.org) in English, Japanese and
Simplified Chinese.

```bash
uv run --only-group docs python scripts/docs.py build      # what CI checks
uv run --only-group docs python scripts/docs.py watch en   # one language, live reload
```

Pages are in `docs/en/`, `docs/ja/` and `docs/zh/`, under the same names; pictures are in
`docs/shared/images/`. Change all three languages together, and the three READMEs too when they
are affected. If you do not know one of the languages, say so in the pull request, and someone
will help.

These commands add Zensical to `.venv` and leave the rest as it is.

## Send a pull request

1. For anything larger than a small fix, open an issue first, so that we can agree on the
   direction.
2. Keep a pull request to one topic. Add a test that fails without your change.
3. Give it a title in English that follows
   [Conventional Commits](https://www.conventionalcommits.org): `feat: …`, `fix: …`, `docs: …`.
   Pull requests are squashed into one commit. The title becomes its message and a line of the
   changelog, so say there what changes for users. Add a `!`, as in `feat!: …`, when it breaks
   something.
4. The tests, the documentation and the title have to pass before it can be merged.

Contributions are made under the [Apache-2.0](LICENSE) license of the project.

## Make a release

For maintainers. The version is in `pyproject.toml` only.

```bash
git switch main && git pull && git switch -c release-X.Y.Z
uv version X.Y.Z
uvx git-cliff@2.14.2 --tag vX.Y.Z -o CHANGELOG.md             # read it through
git commit -am "chore(release): vX.Y.Z"
git push -u origin release-X.Y.Z && gh pr create --fill
```

The name of the branch matters: `release-` makes all tests run. Do not merge anything else before
this one. When it is merged:

```bash
git switch main && git pull
git tag -a vX.Y.Z -m "lazylerobot X.Y.Z"
git push origin vX.Y.Z
```

`.github/workflows/release.yml` then checks that the tag, the version and the changelog agree and
that these files have passed all tests, builds and tries the package, uploads it to [PyPI](https://pypi.org/project/lazylerobot/), and makes a GitHub
release with the notes for this version. A version that is on PyPI cannot be uploaded again.
