"""Fixtures of the graded tests: the version under test as a running server, reached over HTTP only.

The tests use nothing of the codebase but its command line (`python -m pypiserver run`).
"""
from __future__ import annotations

import base64
import io
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from sys import executable as PYTHON  # the interpreter running these tests, for the test server only
from urllib.parse import urljoin

import pytest

START_LIMIT = 30


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


@dataclass
class Answer:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode()


@dataclass
class Link:
    text: str = ""
    attrs: dict[str, str | None] = field(default_factory=dict)

    @property
    def href(self) -> str:
        return self.attrs["href"] or ""


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[Link] = []
        self._open = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(Link(attrs=dict(attrs)))
            self._open = True

    def handle_endtag(self, tag):
        if tag == "a":
            self._open = False

    def handle_data(self, data):
        if self._open:
            self.links[-1].text += data


@dataclass
class Server:
    base: str

    def request(self, method: str, path: str, data: bytes | None = None, headers: dict | None = None, user: str | None = None) -> Answer:
        req = urllib.request.Request(urljoin(self.base, path), data=data, method=method, headers=headers or {})
        if user:
            req.add_header("Authorization", "Basic " + base64.b64encode(user.encode()).decode())
        try:
            with _OPENER.open(req, timeout=20) as resp:
                return Answer(resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read())
        except urllib.error.HTTPError as e:
            with e:
                return Answer(e.code, {k.lower(): v for k, v in e.headers.items()}, e.read())

    def get(self, path: str, user: str | None = None) -> Answer:
        return self.request("GET", path, user=user)

    def links(self, path: str) -> dict[str, Link]:
        answer = self.get(path)
        assert answer.status == 200, (path, answer.status, answer.text[:500])
        parser = _Links()
        parser.feed(answer.text)
        return {link.text: link for link in parser.links}

    def post(self, fields: dict[str, str], upload: tuple[str, bytes] | None = None) -> Answer:
        boundary = uuid.uuid4().hex
        body = io.BytesIO()
        for name, value in fields.items():
            body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        if upload:
            body.write(f'--{boundary}\r\nContent-Disposition: form-data; name="content"; filename="{upload[0]}"\r\n'
                       "Content-Type: application/octet-stream\r\n\r\n".encode())
            body.write(upload[1] + b"\r\n")
        body.write(f"--{boundary}--\r\n".encode())
        return self.request("POST", "/", body.getvalue(), {"Content-Type": f"multipart/form-data; boundary={boundary}"})


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def packages(tmp_path: Path) -> Path:
    folder = tmp_path / "packages"
    folder.mkdir()
    return folder


@pytest.fixture()
def serve(packages: Path, tmp_path: Path) -> Iterator[Callable[..., Server]]:
    """serve(*options, roots=[...]) starts a server; without access options everything is open."""
    running: list[subprocess.Popen] = []

    def start(*options: str, roots: list[Path] | None = None) -> Server:
        port = _free_port()
        access = [] if "-P" in options else ["-P", ".", "-a", "."]
        cmd = [PYTHON, "-m", "pypiserver", "run", "-i", "127.0.0.1", "-p", str(port), "--disable-fallback",
               "--server", "wsgiref", *access, *options, *(str(r) for r in roots or [packages])]
        log_path = tmp_path / f"server-{port}.log"
        with log_path.open("wb") as log:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        running.append(proc)
        server = Server(f"http://127.0.0.1:{port}/")
        end = time.monotonic() + START_LIMIT
        while time.monotonic() < end:
            assert proc.poll() is None, f"the server ended: {log_path.read_text()[-1500:]}"
            try:
                if server.get("/health").status == 200:
                    return server
            except OSError:
                time.sleep(0.05)
        raise AssertionError(f"the server did not answer in {START_LIMIT} s: {log_path.read_text()[-1500:]}")

    yield start
    for proc in running:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
