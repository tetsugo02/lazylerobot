from __future__ import annotations

import multiprocessing
import os
import shutil
from pathlib import Path

import pytest

from lazylerobot import demo

LENGTHS = (40, 60, 30, 50)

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
