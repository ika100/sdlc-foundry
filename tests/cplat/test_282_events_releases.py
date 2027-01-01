"""Spec 282 acceptance tests: a release writes `release-finished` (AC-282.9) and a failed write changes nothing (AC-282.10).

Seams, each the world of the spec that made the command: `cplat platform release` (`platrelease_world`, spec 129), `cplat component
release wait` (`gates236_support.ReleaseWorld`, spec 236) and `cplat system release wait` (`support237`, spec 237). Contract:
design.md "Writers", rows `release-finished`. Nothing reaches GitHub; the clocks are scripted.
"""
import pytest

import cplat
import support_282 as s
from gates236_support import ReleaseWorld
from platrelease_world import run_entry, w  # noqa: F401  (w is a fixture)
from support237 import World as SystemWorld
from test_237_wait import merged_follow_ups, released, stopped_at, tick  # noqa: F401  (fixtures and builders)
from test_237_wait import running as running_component
from test_237_wait import setup as system_setup
from test_237_wait import wait as system_wait
from support237 import now as stamp

TAG = "v5.5.0"


def call(capsys, *argv):
    """One `cplat` call: its exit code, stdout and stderr (the wait helpers of the other specs drop stderr)."""
    capsys.readouterr()
    rc = cplat.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def finished():
    return [e for e in s.retained() if e["kind"] == "release-finished"]


@pytest.fixture()
def comp(tmp_path, monkeypatch):
    return ReleaseWorld(tmp_path, monkeypatch)


@pytest.fixture()
def sysw(tmp_path):
    return SystemWorld(tmp_path)


# ---------------------------------------------------------------- cplat platform release

def test_a_green_release_guard_writes_release_finished_done_before_released_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    w.guard_seq = [[], [], [run_entry(200, branch=TAG)]]
    r = w.run("--confirm", "tag")
    assert r.rc == 0 and f"RELEASED: {TAG}" in r.out, r.text
    [e] = finished()
    assert (e["repo"], e["ref"], e["outcome"], e["run_kind"]) == ("acme/shop", TAG, "done", None)


def test_a_red_release_guard_writes_release_finished_failed_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    w.guard_seq = [[run_entry(201, "completed", "failure", TAG)]]
    assert w.run("--confirm", "tag").rc == 1
    [e] = finished()
    assert (e["repo"], e["ref"], e["outcome"]) == ("acme/shop", TAG, "failed")


def test_a_red_upgrade_e2e_writes_release_finished_failed_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    w.e2e_seq = [[run_entry(10), run_entry(11, conclusion="failure")]]
    assert w.run().rc == 1
    [e] = finished()
    assert (e["ref"], e["outcome"]) == (TAG, "failed")


def test_a_failed_gate_writes_release_finished_failed_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    w.results["gate"] = (1, f"ERROR: {w.merge_sha} has no green upgrade e2e (none): do not tag it")
    assert w.run().rc == 1
    [e] = finished()
    assert (e["ref"], e["outcome"]) == (TAG, "failed")


def test_a_release_that_stops_for_the_confirmation_writes_none_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    r = w.run()
    assert r.rc == 3 and "CONFIRM: tag" in r.out
    assert finished() == []


def test_a_release_whose_e2e_run_never_appears_in_time_writes_none_ac_282_9(w):  # AC-282.9
    w.in_state("merged")
    w.e2e_seq = [[]]
    assert w.run().rc == 1
    assert finished() == []


def test_a_release_ends_the_same_when_its_event_cannot_be_written_ac_282_10(w, capsys):  # AC-282.10
    w.in_state("merged")
    w.guard_seq = [[], [], [run_entry(200, branch=TAG)]]
    s.block_events()
    r = w.run("--confirm", "tag")
    assert r.rc == 0 and f"RELEASED: {TAG}" in r.out, r.text
    assert len(s.notes(r.err)) == 1 and not s.notes(r.out)


# ---------------------------------------------------------------- cplat component release wait

def test_a_tag_wait_that_sees_the_release_green_writes_done_ac_282_9(comp, capsys):  # AC-282.9
    comp.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "completed", "conclusion": "success"}]
    rc, out = comp.wait(capsys, "--tag", "v0.1.0")
    assert rc == 0 and "GREEN:" in out
    [e] = finished()
    assert (e["repo"], e["ref"], e["outcome"], e["run_kind"]) == ("acme/web", "v0.1.0", "done", None)


def test_a_tag_wait_that_sees_the_release_red_writes_failed_ac_282_9(comp, capsys):  # AC-282.9
    comp.jobs = [{"databaseId": 6, "name": "test", "status": "completed", "conclusion": "success"}]
    rc, out = comp.wait(capsys, "--tag", "v0.1.0")
    assert rc == 1 and "RED:" in out
    [e] = finished()
    assert (e["repo"], e["ref"], e["outcome"]) == ("acme/web", "v0.1.0", "failed")


def test_a_commit_wait_and_a_tag_wait_that_times_out_write_none_ac_282_9(comp, capsys):  # AC-282.9
    rc, out = comp.wait(capsys, "--commit", comp.sha)
    assert rc == 0 and "GREEN" in out
    comp.tag_runs = [{"databaseId": 43, "status": "in_progress", "conclusion": None}]
    rc, out = comp.wait(capsys, "--tag", "v0.1.0", "--timeout", "30")
    assert rc in (2, 3), out
    assert finished() == []


def test_a_tag_wait_ends_the_same_when_its_event_cannot_be_written_ac_282_10(comp, capsys):  # AC-282.10
    comp.jobs = [{"databaseId": 9, "name": "release-image (ubuntu-latest)", "status": "completed", "conclusion": "success"}]
    s.block_events()
    rc, out, err = call(capsys, "component", "release", "wait", "--repo", str(comp.repo), "--tag", "v0.1.0")
    assert rc == 0 and "GREEN:" in out
    assert len(s.notes(err)) == 1 and not s.notes(out)


# ---------------------------------------------------------------- cplat system release wait

def test_a_system_release_wait_writes_one_event_per_component_once_ac_282_9(sysw, tick, monkeypatch, capsys):  # AC-282.9
    comps = {"shop-api": released("shop-api"), "shop-worker": stopped_at("shop-worker", "wait-commit", "RED: ci failed", ["RED: ci failed"])}
    system_setup(sysw, monkeypatch, comps, end={"kind": "done", "at": stamp()})
    rc, out = system_wait(capsys, sysw)
    assert rc == 1 and any(ln.startswith("STOPPED:") for ln in out)
    got = {e["repo"]: (e["ref"], e["outcome"], e["run_kind"]) for e in finished()}
    assert got == {"acme/shop-api": ("v0.4.0", "done", None), "acme/shop-worker": ("v0.4.0", "failed", None)}
    system_wait(capsys, sysw)                                                       # the same release is reported once
    assert len(finished()) == 2


def test_a_system_release_wait_that_is_still_waiting_or_times_out_writes_none_ac_282_9(sysw, tick, monkeypatch, capsys):  # AC-282.9
    system_setup(sysw, monkeypatch, {"shop-api": running_component("shop-api", "wait-commit")})
    rc, out = system_wait(capsys, sysw, "--timeout", "60")
    assert rc == 2 and any(ln.startswith("TIMEOUT:") for ln in out)
    assert finished() == []


def test_a_system_release_wait_ends_the_same_when_its_events_cannot_be_written_ac_282_10(sysw, tick, monkeypatch, capsys):  # AC-282.10
    comps = {"shop-api": released("shop-api"), "shop-worker": released("shop-worker")}
    system_setup(sysw, monkeypatch, comps, end={"kind": "done", "at": stamp()})
    s.block_events()
    rc, out, err = call(capsys, "system", "release", "wait", "--repo", str(sysw.gitops))
    assert rc == 0 and "DONE:" in out and not s.notes(out)
    assert len(s.notes(err)) == 2                                                  # one note per event not written
