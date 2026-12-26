"""A stand-in for the Hugging Face Hub, on this computer.

Like the real one, it has the small files itself. Whoever wants a large one is sent to another
server, to an address that is good for a while.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

LARGE = (".parquet", ".mp4")
PAGE = 4
"""So many files are listed at a time."""


def commit_of(folder: Path) -> str:
    return hashlib.sha1(str(folder).encode()).hexdigest()


class FarHub:
    def __init__(self) -> None:
        self.versions: dict[str, dict[str, Path]] = {}
        """The folder of each version of a dataset, under the name of its tag or ``main``."""
        self.private: set[str] = set()
        self.gated: set[str] = set()
        self.token = "hf_right"
        """Who has this one may see everything."""
        self.given = self.over = 0
        """How many addresses of large files have been given out, and for how many of them, the
        first ones, the time is over."""
        self.is_down = False
        self.is_mirror = False
        """Some of them have all files themselves, do not say how large they are, and always
        send the whole file."""
        self.moved_to = ""
        """The address of another Hub, for a mirror that has no files at all."""
        self.asked: list[str] = []
        """What the Hub itself was asked: the method, and the file or the question."""
        self.read: list[tuple[str, int, int]] = []
        """What was read of large files: the name, the first and the last byte."""
        self.told: set[str] = set()
        """Who the other server was told that the user is."""
        self.users: set[str | None] = set()
        """And who the Hub was told."""
        self.refused = 0
        self.problems: list[BaseException] = []
        """What has gone wrong in here. There should be nothing."""
        self._servers = [self._serve(_Hub), self._serve(_Store)]
        self.endpoint, self.store = (f"http://127.0.0.1:{s.server_port}" for s in self._servers)

    def add(self, name: str, folder: Path, *tags: str) -> None:
        self.versions.setdefault(name, {}).update(dict.fromkeys(tags or ("main", "v3.0"), folder))

    def _serve(self, kind: type[_Answers]) -> ThreadingHTTPServer:
        server = _Server(("127.0.0.1", 0), type(kind.__name__, (kind,), {"hub": self}))
        server.problems = self.problems
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        return server

    def close(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()


class _Server(ThreadingHTTPServer):
    problems: list[BaseException]

    def handle_error(self, *_: Any) -> None:
        """Whoever asked may have gone before the answer. Usually that is printed."""
        error = sys.exception()
        if error is not None and not isinstance(error, ConnectionError):
            self.problems.append(error)


class _Answers(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hub: FarHub

    def do_GET(self) -> None:
        if self.hub.is_down:
            self.say(503)
        else:
            self.answer(unquote(urlsplit(self.path).path))

    do_HEAD = do_GET

    def log_message(self, *_: Any) -> None:
        pass

    def answer(self, path: str) -> None:
        raise NotImplementedError

    def say(self, status: int, body: bytes = b"", **headers: object) -> None:
        self.send_response(status)
        for name, value in {"Content-Length": len(body), **headers}.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def say_file(self, file: Path, name: str = "") -> None:
        """All of it, or the part that is asked for. With a name, it is noted: before it is
        sent, so that whoever has got it can rely on that."""
        data = file.read_bytes()
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        first, last = 0, len(data) - 1
        if part is not None:
            first, last = int(part[1]), min(int(part[2] or last), last)
        if name:
            self.hub.read.append((name, first, last))
        if part is None:
            self.say(200, data)
        else:
            where = f"bytes {first}-{last}/{len(data)}"
            self.say(206, data[first : last + 1], Content_Range=where)


class _Hub(_Answers):
    def answer(self, path: str) -> None:
        pattern = r"(?:/api(?:/resolve-cache)?)?/datasets/([^/]+/[^/]+)(?:/(.*))?"
        found = re.fullmatch(pattern, path)
        if found is None:  # once a day, huggingface_hub wants to know something by itself
            self.say(404)
            return
        name, what = found[1], found[2] or ""
        self.hub.asked.append(f"{self.command} {what}")
        self.hub.users.add(self.headers.get("Authorization"))
        versions, knows = self.hub.versions.get(name), self._knows_the_user()
        if versions is None or (name in self.hub.private and not knows):
            self.say(401, X_Error_Code="RepoNotFound", X_Error_Message="Repository not found")
            return
        kind, _, rest = what.partition("/")
        if kind == "refs":
            self._refs(versions)
            return
        version, _, inside = rest.partition("/")
        if "resolve-cache" in path:
            version, inside = kind, rest
        commits = {commit_of(folder): folder for folder in versions.values()}
        folder = commits.get(version) or versions[version or "main"]
        commit = commit_of(folder)
        if kind == "tree":
            self._tree(folder, inside, path)
        elif kind in ("revision", ""):
            files = [{"rfilename": f"{p.relative_to(folder)}"} for p in _files(folder)]
            self._json({"id": name, "sha": commit, "siblings": files, "private": False, "tags": []})
        elif name in self.hub.gated and not knows:
            self.say(403, X_Error_Code="GatedRepo", X_Error_Message="Access is restricted")
        elif not (folder / inside).is_file():
            self.say(404, X_Error_Code="EntryNotFound", X_Error_Message="Entry not found")
        elif "resolve-cache" in path:
            self.say_file(folder / inside)
        elif self.hub.moved_to:
            self.say(308, Location=f"{self.hub.moved_to}{path}")
        elif self.hub.is_mirror:
            data = b"" if self.command == "HEAD" else (folder / inside).read_bytes()
            self.say(200, data)
        else:
            self._send_on(name, folder, inside)

    def _knows_the_user(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.hub.token}"

    def _json(self, value: object, **headers: object) -> None:
        self.say(200, json.dumps(value).encode(), Content_Type="application/json", **headers)

    def _refs(self, versions: dict[str, Path]) -> None:
        def ref(name: str, kind: str) -> dict[str, str]:
            commit = commit_of(versions[name])
            return {"name": name, "ref": f"refs/{kind}/{name}", "targetCommit": commit}

        tags = [ref(name, "tags") for name in versions if name != "main"]
        branches = [ref("main", "heads")] if "main" in versions else []
        self._json({"branches": branches, "converts": [], "tags": tags})

    def _tree(self, folder: Path, inside: str, path: str) -> None:
        asked = parse_qs(urlsplit(self.path).query)
        every = asked.get("recursive", ["false"])[0].lower() == "true"
        root = folder / inside
        if not root.is_dir():
            self.say(404, X_Error_Code="EntryNotFound", X_Error_Message="Entry not found")
            return
        entries = [
            {
                "type": "directory" if p.is_dir() else "file",
                "oid": hashlib.sha1(str(p).encode()).hexdigest(),
                "size": 0 if p.is_dir() else p.stat().st_size,
                "path": str(p.relative_to(folder)),
            }
            for p in sorted(root.rglob("*") if every else root.iterdir())
        ]
        start = int(asked.get("cursor", ["0"])[0])
        more = {}
        if len(entries) > start + PAGE:
            following = f"{self.hub.endpoint}{path}?recursive={every}&cursor={start + PAGE}"
            more = {"Link": f'<{following}>; rel="next"'}
        self._json(entries[start : start + PAGE], **more)

    def _send_on(self, name: str, folder: Path, inside: str) -> None:
        file, commit = folder / inside, commit_of(folder)
        to = f"/api/resolve-cache/datasets/{name}/{commit}/{inside}"
        if file.suffix in LARGE:
            self.hub.given += 1
            to = f"{self.hub.store}/{name}/{commit}/{inside}?Signature={self.hub.given}"
        etag = f'"{hashlib.sha256(file.read_bytes()).hexdigest()}"'
        self.say(
            302 if file.suffix in LARGE else 307,
            b"" if self.command == "HEAD" else b"over there",
            Location=to,
            ETag=etag,
            X_Linked_ETag=etag,
            X_Linked_Size=file.stat().st_size,
            X_Repo_Commit=commit,
            X_HF_Warning="unauthenticated; You are sending unauthenticated requests",
        )


class _Store(_Answers):
    def answer(self, path: str) -> None:
        user = self.headers.get("Authorization")
        if user is not None:
            self.hub.told.add(user)
        if int(parse_qs(urlsplit(self.path).query)["Signature"][0]) <= self.hub.over:
            self.hub.refused += 1
            self.say(403, b"Request has expired")
            return
        _, one, two, commit, inside = path.split("/", 4)
        folder = next(
            folder
            for folder in self.hub.versions[f"{one}/{two}"].values()
            if commit_of(folder) == commit
        )
        self.say_file(folder / inside, inside)


def _files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.is_file())
