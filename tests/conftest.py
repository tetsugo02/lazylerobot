from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from lazylerobot import demo

LENGTHS = (40, 60, 30, 50)


@pytest.fixture(autouse=True)
def _private_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture(scope="session", params=[1, 3], ids=["file-per-episode", "shared-files"])
def original(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return make_original(tmp_path_factory, request.param)


def make_original(factory: pytest.TempPathFactory, per_file: int) -> Path:
    root = factory.mktemp("original") / "demo"
    return demo.create(root, LENGTHS, per_file=per_file, with_done=True)


@pytest.fixture
def dataset(original: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(original, tmp_path / "demo"))
