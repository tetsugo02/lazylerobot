from __future__ import annotations

import multiprocessing
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from far_hub import FarHub

from lazylerobot import demo
from lazylerobot.remote.place import OtherComputer
from lazylerobot.remote.ssh import Connection

LENGTHS = (40, 60, 30, 50)

# LeRobot leaves a copy of the tables of each dataset that it opens in the cache of the user, and
# the tests make hundreds of them. This has to be set before it is imported.
_CACHE = tempfile.TemporaryDirectory(prefix="lazylerobot-tests-")
os.environ["HF_DATASETS_CACHE"] = _CACHE.name

# As in lazylerobot.edit.worker: a process that is forked while there are threads can hang, and
# once in a while the tests did.
multiprocessing.set_start_method("spawn")


@pytest.fixture(autouse=True)
def _private_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


LAYOUTS = {"shared-files": 3, "file-per-episode": 1}
"""How many episodes share a file. LAZYLEROBOT_QUICK is for a first look: only one of them."""
if os.environ.get("LAZYLEROBOT_QUICK"):
    del LAYOUTS["file-per-episode"]


@pytest.fixture(scope="session", params=LAYOUTS.values(), ids=LAYOUTS.keys())
def original(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_original(tmp_path_factory, request.param)


def make_original(factory: pytest.TempPathFactory, per_file: int) -> Path:
    root = factory.mktemp("original") / "demo"
    return demo.create(root, LENGTHS, per_file=per_file, with_done=True)


@pytest.fixture
def dataset(original: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(original, tmp_path / "demo"))


# --- another computer, which is this one


def stand_in(path: Path, command: str) -> None:
    """A program that is found before the real one."""
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'#!/bin/sh\nexec {command} "$@"\n')
    path.chmod(0o755)


@pytest.fixture
def far(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The home on a computer that is reached with a stand-in for ssh."""
    home = tmp_path / "far"
    home.mkdir()
    stand_in(tmp_path / "bin" / "ssh", f'"{sys.executable}" "{Path(__file__).parent}/far_ssh.py"')
    program = "import sys; from lazylerobot.cli import main; sys.exit(main())"
    stand_in(tmp_path / "bin" / "lazylerobot", f"\"{sys.executable}\" -c '{program}'")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"), prepend=os.pathsep)
    monkeypatch.setenv("FAR_HOME", str(home))
    monkeypatch.setenv("FAR_LOG", str(tmp_path / "log"))
    return home


@pytest.fixture
def place(far: Path) -> Iterator[OtherComputer]:
    connection = Connection("robot-pc")
    yield OtherComputer(connection)
    connection.close()


# --- the Hugging Face Hub, which is on this computer, too


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FarHub]:
    """A stand-in for it, on which nobody is logged in. LeRobot has no datasets here yet."""
    far_hub = FarHub()
    for name in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HF_LEROBOT_HOME", str(tmp_path / "lerobot"))
    # This process knows them already; the one that saves reads them again.
    for name, value in {
        "ENDPOINT": far_hub.endpoint,
        "HF_TOKEN_PATH": str(tmp_path / "token"),
    }.items():
        monkeypatch.setattr(f"huggingface_hub.constants.{name}", value)
        monkeypatch.setenv(name if name.startswith("HF_") else f"HF_{name}", value)
    monkeypatch.setattr("lazylerobot.remote.hub.PAUSE", 0)
    stand_in(tmp_path / "bin" / "ssh", f'touch "{tmp_path}/ssh-was-started"; false')
    monkeypatch.setenv("PATH", str(tmp_path / "bin"), prepend=os.pathsep)
    yield far_hub
    far_hub.close()
    assert not far_hub.problems
    assert not (tmp_path / "ssh-was-started").exists()  # the Hub is not reached that way
