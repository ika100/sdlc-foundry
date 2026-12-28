"""#1083: `system status` shows the revision Argo CD synced next to the head of main, and says when Argo lags."""
import json
from pathlib import Path

import status

HEAD = "a" * 40
OLD = "b" * 40


def _apps(*revs):
    return json.dumps({"items": [{"status": {"sync": {"revision": r}}} for r in revs]})


def _fake(monkeypatch, apps):
    monkeypatch.setattr(status, "sh", lambda cmd: f"{HEAD}\trefs/heads/main" if "ls-remote" in cmd else apps)


def test_lag_line_when_argo_is_behind(monkeypatch):
    _fake(monkeypatch, _apps(OLD, HEAD))
    out = "\n".join(status.revision_lines(Path("."), ["ctx"]))
    assert "main head aaaaaaa" in out and "synced aaaaaaa, bbbbbbb" in out and "behind main" in out
    assert "has not picked up the latest merge" in out


def test_no_lag_line_when_in_sync(monkeypatch):
    _fake(monkeypatch, _apps(HEAD))
    out = "\n".join(status.revision_lines(Path("."), "ENV=ctx"))
    assert "synced aaaaaaa" in out and "behind" not in out


def test_unreadable_cluster_and_no_context(monkeypatch):
    _fake(monkeypatch, None)
    assert "unknown" in "\n".join(status.revision_lines(Path("."), ["ctx"]))
    assert status.revision_lines(Path("."), None) == []
