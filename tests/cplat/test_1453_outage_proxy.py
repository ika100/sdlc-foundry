"""#1453: the service-python template ships a DB-outage proxy that cuts and restores on Linux and macOS alike.

The proxy stands in front of an echo server here (no Postgres needed): cut() resets live connections,
refuses new ones and leaves no proxy thread running; restore() serves again on the same port.
"""
from __future__ import annotations

import importlib.util
import socket
import socketserver
import threading
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "templates" / "service-python" / "scripts" / "outage_proxy.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("outage_proxy_1453", HELPER)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Echo(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        while data := self.request.recv(4096):
            self.request.sendall(data)


@pytest.fixture()
def echo() -> Iterator[tuple[str, int]]:
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Echo)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[0], server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture()
def proxy(echo: tuple[str, int]) -> Iterator[object]:
    mod = _load()
    with mod.OutageProxy.for_url(f"postgresql://app:secret@{echo[0]}:{echo[1]}/tasks") as p:
        yield p


def _roundtrip(port: int, payload: bytes = b"ping") -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
        sock.sendall(payload)
        return sock.recv(4096)


def _proxy_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("outage-proxy")]


def test_forwards_and_rewrites_the_url(proxy) -> None:
    assert _roundtrip(proxy.port) == b"ping"
    assert proxy.url == f"postgresql://app:secret@127.0.0.1:{proxy.port}/tasks"


def test_cut_resets_live_connections_and_refuses_new_ones(proxy) -> None:
    live = socket.create_connection(("127.0.0.1", proxy.port), timeout=3)
    live.sendall(b"a")
    assert live.recv(16) == b"a"
    proxy.cut()
    assert proxy.is_cut
    _assert_dead(live)
    for _ in range(20):   # a blocked accept() would let one of these through (#1453)
        with pytest.raises(OSError):
            _roundtrip(proxy.port)
    assert _proxy_threads() == []
    live.close()


def _assert_dead(sock: socket.socket) -> None:
    """The live connection reads EOF or is reset: either way no data flows through it any more."""
    try:
        sock.sendall(b"b")
        data = sock.recv(16)
    except OSError:
        return
    assert data == b""


def test_restore_serves_again_on_the_same_port(proxy) -> None:
    port = proxy.port
    for _ in range(3):
        proxy.cut()
        proxy.restore()
        assert proxy.port == port
        assert _roundtrip(port) == b"ping"


def test_close_leaves_no_thread(echo: tuple[str, int]) -> None:
    mod = _load()
    with mod.OutageProxy(*echo) as p:
        conns = [socket.create_connection(("127.0.0.1", p.port), timeout=3) for _ in range(3)]
        for c in conns:
            c.sendall(b"x")
            assert c.recv(4) == b"x"
    assert _proxy_threads() == []
    for c in conns:
        c.close()


def test_python_tester_points_to_the_helper() -> None:
    assert "scripts/outage_proxy.py" in (ROOT / "plugins" / "svc" / "agents" / "tester.md").read_text()
