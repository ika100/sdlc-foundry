"""Spec 252 acceptance tests: a new `cplat system release` skips a component whose previous follow-up PR is still open (AC-252.5, guard).

Seams as in test_237_start (`sysrelease.spawn` / `.alive`, `promote.component_clone`, `comprelease.target`) and the waiter's
`pr_state` / `alive`; the record of the previous release is written by the real `sysrelease_waiter.start`.
"""
import pytest

import comprelease
import cplat
import promote
from support237 import COMMIT, World, mod
from support252 import Waiter, isolate


@pytest.fixture()
def w(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    return World(tmp_path)


class Seams:
    def __init__(self, w, monkeypatch):
        self.s = mod("sysrelease")
        self.w, self.spawned, self.asked_target = w, [], []
        monkeypatch.setattr(self.s, "spawn", self.spawn)
        monkeypatch.setattr(self.s, "alive", lambda pid: False)
        monkeypatch.setattr(promote, "component_clone", lambda gitops, slug: w.clones[slug.split("/")[-1]])
        monkeypatch.setattr(comprelease, "target", self.target)

    def spawn(self, gitops):
        self.spawned.append(str(gitops))
        return {"pid": 4242, "log": "/logs/driver.log", "started": "2026-12-12T10:00:00"}

    def target(self, clone):
        self.asked_target.append(clone.name)
        name = clone.name
        return {"ok": True, "commit": COMMIT[name], "version": "v0.5.0", "previous": "v0.4.0", "source": "main",
                "subjects": ["feat: a thing"], "version_file": None, "shape": "service-python", "main": COMMIT[name], "after": [],
                "staging": None, "why": "main"}


def release_before(w, wt, name="shop-api"):
    """A release of v0.4.0 that left its follow-up PR (and the waiter's record) behind."""
    url = f"https://github.com/acme/{name}/pull/6"
    wt.m.start(w.gitops, w.entry(name), url, w.clones[name] / ".git" / "cplat-system-release" / "v0.4.0")
    return url


def run(w, capsys):
    capsys.readouterr()
    rc = cplat.main(["system", "release", "--repo", str(w.gitops)])
    return rc, capsys.readouterr().out.splitlines()


def test_a_component_with_an_open_follow_up_pr_is_skipped_with_its_reason_ac_252_5(w, monkeypatch, capsys):  # AC-252.5
    seams = Seams(w, monkeypatch)
    wt = Waiter(monkeypatch)
    url = release_before(w, wt)
    rc, out = run(w, capsys)
    assert rc == 0
    assert f"skip shop-api: follow-up PR {url} of v0.4.0 is not merged yet" in out
    assert any(ln.startswith("release shop-worker:") for ln in out)
    assert [s["name"] for s in w.state()["skipped"]] == ["shop-api"]
    assert [c["name"] for c in w.state()["components"]] == ["shop-worker"]
    assert "shop-api" not in seams.asked_target             # the guard comes before the target is read


def test_a_merged_follow_up_pr_does_not_hold_the_next_release_back_ac_252_5(w, monkeypatch, capsys):  # AC-252.5
    Seams(w, monkeypatch)
    wt = Waiter(monkeypatch)
    url = release_before(w, wt)
    wt.states[url] = "merged"
    rc, out = run(w, capsys)
    assert rc == 0 and any(ln.startswith("release shop-api:") for ln in out)
    assert not any("not merged yet" in ln for ln in out)


def test_with_every_component_held_back_nothing_is_started_ac_252_5(w, monkeypatch, capsys):  # AC-252.5
    seams = Seams(w, monkeypatch)
    wt = Waiter(monkeypatch)
    release_before(w, wt, "shop-api")
    release_before(w, wt, "shop-worker")
    rc, out = run(w, capsys)
    assert rc == 0 and "nothing to release" in out and not seams.spawned
