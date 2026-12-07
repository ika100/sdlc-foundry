"""Spec 237 acceptance tests: `cplat system release` (AC-237.4), as design.md "`cplat system release`" describes it.

Seams: `sysrelease.spawn` and `sysrelease.alive`, and the Contract's own lookups `promote.component_clone(gitops, repo)` (the clone) and
`comprelease.target(clone)` (the target); the start must resolve both at call time, as `module.function(...)`. The gitops repo and the clones are real local git
directories; no process starts and nothing reaches the network.
"""
import json
import re

import pytest

import comprelease
import cplat
import promote
from support237 import COMMIT, World, mod


@pytest.fixture()
def w(tmp_path):
    return World(tmp_path)


class Seams:
    def __init__(self, w, monkeypatch, refuse=None, live=False):
        self.s = mod("sysrelease")
        self.w, self.spawned, self.live = w, [], live
        self.refuse = refuse or {}
        monkeypatch.setattr(self.s, "spawn", self.spawn)
        monkeypatch.setattr(self.s, "alive", lambda pid: self.live)
        monkeypatch.setattr(promote, "component_clone", lambda gitops, slug: w.clones[slug.split("/")[-1]])
        monkeypatch.setattr(comprelease, "target", self.target)

    def spawn(self, gitops):
        self.spawned.append(str(gitops))
        return {"pid": 4242, "log": "/logs/driver.log", "started": "2026-12-07T10:00:00"}

    def target(self, clone):
        name = clone.name
        if name in self.refuse:
            return {"ok": False, "reason": self.refuse[name], "staging": None, "candidate": COMMIT[name], "next": "promote it first"}
        return {"ok": True, "commit": COMMIT[name], "version": "v0.4.0", "previous": "v0.3.1", "source": "main",
                "subjects": ["feat: a thing"], "version_file": None, "shape": "service-python", "main": COMMIT[name], "after": [],
                "staging": None, "why": "main"}


def run(w, capsys, *args):
    capsys.readouterr()
    rc = cplat.main(["system", "release", "--repo", str(w.gitops), *args])
    return rc, capsys.readouterr().out.splitlines()


def test_prints_one_line_per_component_then_the_driver_and_the_next_step_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch)
    rc, out = run(w, capsys)
    assert rc == 0
    release = [ln for ln in out if ln.startswith("release ")]
    assert release == [f"release shop-api: v0.3.1 -> v0.4.0 on {COMMIT['shop-api']}",
                       f"release shop-worker: v0.3.1 -> v0.4.0 on {COMMIT['shop-worker']}"]
    assert any(re.fullmatch(r"driver: pid 4242, log /logs/driver\.log", ln) for ln in out)
    assert "next: cplat system release wait" in out
    assert len(seams.spawned) == 1


def test_a_first_release_prints_none_as_its_previous_version_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch)
    real = seams.target

    def first(clone):
        d = real(clone)
        d.update(previous=None, version="v0.1.0")
        return d

    monkeypatch.setattr(seams.s, "target", first)
    rc, out = run(w, capsys)
    assert rc == 0 and f"release shop-api: none -> v0.1.0 on {COMMIT['shop-api']}" in out


def test_a_component_with_nothing_new_is_skipped_with_its_reason_and_the_other_is_released_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch, refuse={"shop-worker": "nothing new since v0.2.0"})
    rc, out = run(w, capsys)
    assert rc == 0
    assert "skip shop-worker: nothing new since v0.2.0" in out
    assert any(ln.startswith("release shop-api:") for ln in out)
    assert len(seams.spawned) == 1


def test_another_refusal_names_the_next_step_of_the_target_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    Seams(w, monkeypatch, refuse={"shop-worker": "staging pins nothing"})
    rc, out = run(w, capsys)
    assert rc == 0 and "skip shop-worker: staging pins nothing; next: promote it first" in out


def test_the_state_lists_the_released_and_the_skipped_components_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    Seams(w, monkeypatch, refuse={"shop-worker": "nothing new since v0.2.0"})
    run(w, capsys)
    st = w.state()
    assert st["system"] == "shop" and st["driver"]["pid"] == 4242
    assert [(c["name"], c["commit"], c["version"], c["clone"]) for c in st["components"]] == [
        ("shop-api", COMMIT["shop-api"], "v0.4.0", str(w.clones["shop-api"]))]
    assert [(s["name"], s["reason"]) for s in st["skipped"]] == [("shop-worker", "nothing new since v0.2.0")]


def test_nothing_to_release_starts_nothing_and_exits_0_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch, refuse={"shop-api": "nothing new since v0.4.0", "shop-worker": "nothing new since v1.0.0"})
    rc, out = run(w, capsys)
    assert rc == 0 and "nothing to release" in out
    assert not seams.spawned and not any(ln.startswith(("driver:", "next:")) for ln in out)
    assert (w.state()).get("driver") is None


def test_a_repo_of_another_shape_exits_1_naming_component_release_and_changes_nothing_ac_237_4(tmp_path, monkeypatch, capsys):  # AC-237.4
    other = World(tmp_path, shape="service-python")
    seams = Seams(other, monkeypatch)
    rc, out = run(other, capsys)
    assert rc == 1 and len(out) == 1 and "/component:release" in out[0]
    assert not seams.spawned
    assert not (other.git_dir() / "cplat-system-release.json").exists()


def test_a_live_driver_is_reported_again_and_no_second_one_starts_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch)
    run(w, capsys)
    seams.live = True
    before = json.dumps(w.state(), sort_keys=True)
    rc, out = run(w, capsys)
    assert rc == 0 and len(seams.spawned) == 1
    assert out == ["driver: pid 4242, log /logs/driver.log", "next: cplat system release wait"]
    assert json.dumps(w.state(), sort_keys=True) == before


def test_a_dead_driver_does_not_block_a_new_start_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch)
    run(w, capsys)
    rc, _ = run(w, capsys)
    assert rc == 0 and len(seams.spawned) == 2


def test_a_failed_spawn_exits_1_with_one_line_ac_237_4(w, monkeypatch, capsys):  # AC-237.4
    seams = Seams(w, monkeypatch)

    def boom(gitops):
        raise OSError("no such file")

    monkeypatch.setattr(seams.s, "spawn", boom)
    capsys.readouterr()
    rc = cplat.main(["system", "release", "--repo", str(w.gitops)])
    cap = capsys.readouterr()
    assert rc == 1 and "cannot start the release driver" in cap.out + cap.err
