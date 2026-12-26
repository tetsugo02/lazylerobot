"""Datasets on the Hugging Face Hub. They are read in parts, like those on another computer.

``huggingface_hub`` takes care of the login, of mirrors and of proxies. The Hub itself only has the
small files. For each of the others it gives out an address on some other server, which is good for
about an hour.
"""

from __future__ import annotations

import contextlib
import os
import queue
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, InvalidStateError
from dataclasses import dataclass
from pathlib import Path
from stat import S_IFDIR, S_IFREG
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from huggingface_hub import HfApi, constants
from huggingface_hub.errors import (
    EntryNotFoundError,
    GatedRepoError,
    HfHubHTTPError,
    HFValidationError,
    HTTPError,
    RepositoryNotFoundError,
)
from huggingface_hub.utils import (
    build_hf_headers,
    get_session,
    hf_raise_for_status,
    logging,
    validate_repo_id,
)

from lazylerobot.dataset.reader import INFO, SUPPORTED_VERSION, DatasetError
from lazylerobot.remote.files import Files, RemotePath
from lazylerobot.remote.sftp import Attributes, ConnectionLost

THREADS = 16
"""Parts of files that are fetched at a time."""

TRIES, PAUSE = 3, 0.5
"""How often something is asked for, and the seconds after which it is asked for again. They get
longer."""

TIMEOUT = 20.0

PREFIX = "hf://datasets"
LOGIN = "log in first: hf auth login"

logging.set_verbosity_error()  # its advice would land in the middle of the screen


# --- which dataset is meant


def home() -> Path:
    """Where LeRobot keeps datasets, each in a folder of its name."""
    given = os.environ.get("HF_LEROBOT_HOME")
    return Path(given or Path(constants.HF_HOME) / "lerobot").expanduser()


def copy_here(repo_id: str) -> Path | None:
    """The dataset of this name on this computer, if there is one that LeRobot would take."""
    _check_name(repo_id)
    root = home() / repo_id
    # Early versions of LeRobot downloaded to there. It does not trust these any more: they may
    # be out of date.
    downloaded = (root / ".cache/huggingface/download").exists()
    return root if (root / INFO).is_file() and not downloaded else None


def named(address: str) -> tuple[str, str] | None:
    """The dataset and its version in an address such as ``hf://datasets/lerobot/pusht@1a2b3c``."""
    found = re.fullmatch(rf"{PREFIX}/([^@]+)@([0-9a-f]+)", address)
    return (found[1], found[2]) if found else None


def _check_name(repo_id: str) -> None:
    try:
        validate_repo_id(repo_id)
    except HFValidationError as error:
        raise DatasetError(
            f"{repo_id} is not the name of a dataset on the Hugging Face Hub; "
            "they look like lerobot/pusht"
        ) from error


# --- reading it


class _Threads:
    """Unlike those of a ThreadPoolExecutor, they do not keep the program from ending."""

    def __init__(self, count: int) -> None:
        self._work: queue.SimpleQueue[tuple[Future[Any], Callable[[], Any]]] = queue.SimpleQueue()
        self._waiting: set[Future[Any]] = set()
        self._closed = False
        self._lock = threading.Lock()
        for _ in range(count):
            threading.Thread(target=self._run, name="hub", daemon=True).start()

    def submit[T](self, work: Callable[[], T]) -> Future[T]:
        future: Future[T] = Future()
        with self._lock:
            if self._closed:
                future.set_exception(ConnectionLost("it has been closed"))
            else:
                self._waiting.add(future)
                self._work.put((future, work))
        return future

    def _run(self) -> None:
        while True:
            future, work = self._work.get()
            if future.done():
                continue
            # It can be done in the meantime: when it is closed, nobody waits for the rest.
            with contextlib.suppress(InvalidStateError):
                try:
                    result = work()
                except Exception as error:
                    future.set_exception(error)
                else:
                    future.set_result(result)
            with self._lock:
                self._waiting.discard(future)

    def close(self) -> None:
        with self._lock:
            self._closed, waiting = True, list(self._waiting)
            self._waiting.clear()
        for future in waiting:
            with contextlib.suppress(InvalidStateError):
                future.set_exception(ConnectionLost("it has been closed"))


class _Asked[T]:
    """Something that has been asked for. If it did not arrive, it is asked for again when somebody
    wants it the next time: unlike ssh, the Hub is there again when the network is."""

    def __init__(self, ask: Callable[[], Future[T]]) -> None:
        self._ask, self._answer, self._is_lost = ask, ask(), False

    def result(self) -> T:
        if self._is_lost:
            self._answer, self._is_lost = self._ask(), False
        try:
            return self._answer.result()
        except ConnectionLost:
            self._is_lost = True
            raise


def _known[T](value: T) -> Future[T]:
    future: Future[T] = Future()
    future.set_result(value)
    return future


@dataclass(frozen=True)
class _Address:
    """Where a file can be fetched for now."""

    url: str
    size: int


class Hub:
    """One dataset on the Hub, as it was when it was opened. A source for ``Files``."""

    host, prefix = "the Hugging Face Hub", PREFIX
    block = 1 << 18

    def __init__(self, repo_id: str) -> None:
        _check_name(repo_id)
        self.repo_id, self._root = repo_id, f"/{repo_id}"
        self.received = 0
        """How many bytes of files have arrived."""
        self._api = HfApi()
        self._server = urlsplit(self._api.endpoint).netloc
        self._lock = threading.Lock()
        self._locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
        self._addresses: dict[str, _Address] = {}
        self._folders: dict[str, dict[str, Attributes]] = {}
        with self._explained():
            self.commit = _newest(self._api.list_repo_refs(repo_id, repo_type="dataset"))
        self._mark = int(self.commit[:8], 16)
        self._meta = self._list("meta", recursive=True)
        self._threads = _Threads(THREADS)

    @property
    def root(self) -> RemotePath:
        return RemotePath(self._root, files=Files(self))

    def close(self) -> None:
        """Whoever still waits for something is told that it does not come."""
        self._threads.close()

    def sizes(self) -> dict[str, int]:
        """All files and how many bytes they have."""
        found = self._list("", recursive=True)
        return {name: a.size for name, a in found.items() if not a.is_folder}

    @contextlib.contextmanager
    def _explained(self) -> Iterator[None]:
        """Around what ``huggingface_hub`` asks by itself."""
        try:
            yield
        except (HTTPError, OSError) as error:
            raise ConnectionLost(self._why(error)) from error

    def _why(self, error: Exception) -> str:
        """What has gone wrong, and what the user can do about it."""
        if isinstance(error, GatedRepoError):
            page = f"{self._api.endpoint}/datasets/{self.repo_id}"
            return f"to see {self.repo_id}, accept its terms on {page}, and {LOGIN}"
        if isinstance(error, RepositoryNotFoundError):
            return (
                f"there is no dataset {self.repo_id} on the Hugging Face Hub, or it is private. "
                f"To see it then, {LOGIN}"
            )
        text = next(iter(str(error).splitlines()), "") or type(error).__name__
        if isinstance(error, HfHubHTTPError):
            return f"the Hugging Face Hub does not give out {self.repo_id}: {text}"
        return f"the Hugging Face Hub cannot be reached: {text}"

    # --- as a source for Files

    def _name(self, path: str) -> str:
        """The name of a file within the dataset."""
        return path.removeprefix(self._root).strip("/")

    def real(self, path: str) -> Future[str]:
        return _known(path)

    def stat(self, path: str) -> Future[Attributes] | _Asked[Attributes]:
        name = self._name(path)
        if name in ("", "meta"):
            return _known(self._attributes(None))
        if name.startswith("meta/"):
            if name in self._meta:
                return _known(self._meta[name])
            missing: Future[Attributes] = Future()
            missing.set_exception(FileNotFoundError(path))
            return missing
        return self._later(lambda: self._attributes(self._address(name).size))

    def folder(self, path: str) -> dict[str, Attributes]:
        name = self._name(path)
        if name.partition("/")[0] == "meta":
            found = self._meta
        else:
            if name not in self._folders:
                self._folders[name] = self._list(name, recursive=False)
            found = self._folders[name]
        start = f"{name}/" if name else ""
        inside = {n.removeprefix(start): a for n, a in found.items() if n.startswith(start)}
        return {n: a for n, a in inside.items() if "/" not in n}

    def open(self, path: str) -> Future[bytes]:
        name = self._name(path)
        self._threads.submit(lambda: self._address(name))  # it will be needed
        return _known(name.encode())

    def read(self, handle: bytes, start: int, size: int) -> _Asked[bytes]:
        return self._later(lambda: self._part(handle.decode(), start, size))

    def release(self, handle: bytes) -> None:
        pass

    def _later[T](self, work: Callable[[], T]) -> _Asked[T]:
        return _Asked(lambda: self._threads.submit(work))

    def _attributes(self, size: int | None) -> Attributes:
        """Without a size, those of a folder. Instead of a time there is a number that is another
        one for each version of the dataset."""
        return Attributes(size or 0, S_IFDIR if size is None else S_IFREG, self._mark)

    def _list(self, folder: str, recursive: bool) -> dict[str, Attributes]:
        where = {"revision": self.commit, "repo_type": "dataset"}
        with self._explained(), contextlib.suppress(EntryNotFoundError):
            entries = self._api.list_repo_tree(
                self.repo_id, folder or None, recursive=recursive, **where
            )
            return {e.path: self._attributes(getattr(e, "size", None)) for e in entries}
        return {}

    def _part(self, name: str, start: int, size: int) -> bytes:
        address = self._address(name)
        last = min(start + size, address.size) - 1
        if last < start:
            return b""
        part = {"Range": f"bytes={start}-{last}"}
        answer = self._send("GET", address.url, part)
        if answer.status_code in (401, 403):  # its time is over
            answer = self._send("GET", self._address(name, instead_of=address).url, part)
        self._check(answer, name)
        data: bytes = answer.content
        if answer.status_code == 200:  # the whole file: a mirror may know no parts
            data = data[start : last + 1]
        with self._lock:
            self.received += len(data)
        return data

    def _address(self, name: str, instead_of: _Address | None = None) -> _Address:
        """Asked for only once, also when several want to know it at the same time."""
        with self._lock:
            lock = self._locks[name]
        with lock:
            if self._addresses.get(name) in (None, instead_of):
                self._addresses[name] = self._find(name)
            return self._addresses[name]

    def _find(self, name: str) -> _Address:
        url = f"{self._api.endpoint}/datasets/{self.repo_id}/resolve/{self.commit}/{quote(name)}"
        for _ in range(5):  # a mirror may send us on to the Hub itself
            answer = self._send("HEAD", url, {})
            self._check(answer, name)
            size = answer.headers.get("X-Linked-Size")
            if size is None and "Location" not in answer.headers:  # it does not say
                folder, _, last = f"{self._root}/{name}".rpartition("/")
                size = self.folder(folder)[last].size
            url = urljoin(url, answer.headers.get("Location", url))
            if size is not None:
                return _Address(url, int(size))
        raise ConnectionLost(f"the Hugging Face Hub sends everyone in circles for {name}")

    def _send(self, method: str, url: str, headers: dict[str, str]) -> Any:
        """Ask a server, and again if something goes wrong on the way."""
        headers = {**headers, "Accept-Encoding": "identity"}
        if urlsplit(url).netloc == self._server:  # nobody else is told who the user is
            headers |= build_hf_headers()
        problem = ""
        for attempt in range(TRIES):
            time.sleep(attempt * PAUSE)
            try:
                answer = get_session().request(
                    method, url, headers=headers, timeout=TIMEOUT, follow_redirects=False
                )
            except (HTTPError, OSError) as error:
                problem = str(error) or type(error).__name__
                continue
            if answer.status_code < 500 and answer.status_code != 429:
                return answer
            problem = f"{urlsplit(url).netloc} answers {answer.status_code}"
        raise ConnectionLost(f"the Hugging Face Hub cannot be reached: {problem}")

    def _check(self, answer: Any, name: str) -> None:
        if answer.status_code < 400:
            return
        try:
            hf_raise_for_status(answer)
        except EntryNotFoundError as error:
            raise FileNotFoundError(name) from error
        except (HTTPError, OSError) as error:
            raise PermissionError(self._why(error)) from error


def _newest(refs: Any) -> str:
    """The commit with the dataset. LeRobot gives it a tag that names the version of the format.
    Who uploads in another way may not do so: then it is the latest one."""
    tags = {tag.name: tag.target_commit for tag in refs.tags}
    fitting = [name for name in tags if re.fullmatch(rf"{re.escape(SUPPORTED_VERSION)}\d+", name)]
    if fitting:
        return str(tags[max(fitting, key=lambda name: int(name.rpartition(".")[2]))])
    latest = [branch.target_commit for branch in refs.branches if branch.name == "main"]
    if not latest:
        raise DatasetError("there is nothing in it yet")
    return str(latest[0])
