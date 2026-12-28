"""Spec 252 acceptance tests: `cplat system release wait` ends `DONE:` without waiting for the follow-up PRs (AC-252.2), prints the
Follow-up PR cell from the waiter's state (AC-252.3) and still ends `STOPPED:` for a follow-up PR that was not opened (AC-252.6, guard).

Seams: the scripted clock of spec 143, `sysrelease.alive` (the driver), the waiter's `pr_state` / `alive` (support252.Waiter), and the
two files under the gitops repo's git dir, written in the design's format.
"""
import re

import pytest

import cplat
from support237 import COMMIT, World, mod, now, step, wait_clock
from support252 import Waiter, isolate


@pytest.fixture()
def w(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    return World(tmp_path)


@pytest.fixture()
def tick(monkeypatch):
    return wait_clock(monkeypatch)


def url(name, n=9):
    return f"https://github.com/acme/{name}/pull/{n}"


def released(name, pid=7001, log=None, n=9, **over):
    r = {"state": "released", "clone": f"/clones/{name}", "steps": [step("target"), step("tag")], "stopped": None,
         "result": {"version": "v0.4.0", "commit": COMMIT[name], "tag_job": "release-image", "follow_up": url(name, n),
                    "follow_up_pid": pid, "follow_up_log": log or f"/logs/follow-up-{name}.log", "issues": ["#42", "#7"]}}
    r.update(over)
    return r


def setup(w, monkeypatch, comps, end=None):
    s = mod("sysrelease")
    monkeypatch.setattr(s, "alive", lambda pid: False)
    w.write_state([w.entry(n) for n in comps])
    w.write_progress(comps, end=end)


def wait(capsys, w):
    capsys.readouterr()
    rc = cplat.main(["system", "release", "wait", "--repo", str(w.gitops)])
    return rc, capsys.readouterr().out.splitlines()


def row(out, name):
    line = next(ln for ln in out if ln.startswith(f"| {name} |"))
    return [c.strip() for c in line.split("|")[1:-1]]


def head(out):
    return [ln for ln in out if ln.startswith(("DONE:", "STOPPED:", "WAIT:", "TIMEOUT:"))]


# ---------------- AC-252.2: DONE without the follow-up wait ----------------

def test_done_names_how_many_follow_up_prs_still_merge_ac_252_2(w, tick, monkeypatch, capsys):  # AC-252.2
    wt = Waiter(monkeypatch)
    wt.live.update({7001, 7002})
    comps = {"shop-api": released("shop-api", pid=7001), "shop-worker": released("shop-worker", pid=7002)}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 0
    assert head(out) == ["DONE: system shop released 2 component(s), skipped 0; 2 follow-up PR(s) merge in the background"]
    assert tick.slept == 0                              # no wait for a follow-up PR


def test_done_counts_only_the_follow_ups_that_still_merge_ac_252_2(w, tick, monkeypatch, capsys):  # AC-252.2
    wt = Waiter(monkeypatch)
    wt.live.add(7001)
    wt.states[url("shop-worker")] = "merged"
    comps = {"shop-api": released("shop-api", pid=7001), "shop-worker": released("shop-worker", pid=7002)}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 0
    assert head(out) == ["DONE: system shop released 2 component(s), skipped 0; 1 follow-up PR(s) merge in the background"]


def test_done_without_a_merging_follow_up_has_no_suffix_ac_252_2(w, tick, monkeypatch, capsys):  # AC-252.2
    wt = Waiter(monkeypatch, default_state="merged")
    comps = {"shop-api": released("shop-api"), "shop-worker": released("shop-worker")}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 0
    assert head(out) == ["DONE: system shop released 2 component(s), skipped 0"]


def test_the_wait_ends_when_the_driver_ends_whatever_the_waiters_do_ac_252_2(w, tick, monkeypatch, capsys):  # AC-252.2
    wt = Waiter(monkeypatch)
    wt.live.add(7001)
    setup(w, monkeypatch, {"shop-api": released("shop-api", pid=7001)}, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 0 and head(out)[0].startswith("DONE:") and tick.slept == 0


def test_each_report_asks_github_once_per_component_with_a_follow_up_ac_252_2(w, tick, monkeypatch, capsys):  # AC-252.2
    wt = Waiter(monkeypatch)
    comps = {"shop-api": released("shop-api"), "shop-worker": released("shop-worker")}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    wait(capsys, w)
    assert sorted(wt.asked) == sorted([url("shop-api"), url("shop-worker")])


# ---------------- AC-252.3: the Follow-up PR cell ----------------

def test_merged_is_shown_only_when_github_says_so_ac_252_3(w, tick, monkeypatch, capsys):  # AC-252.3
    wt = Waiter(monkeypatch)
    wt.states[url("shop-api")] = "merged"
    wt.live.add(7002)
    comps = {"shop-api": released("shop-api"), "shop-worker": released("shop-worker", pid=7002)}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert row(out, "shop-api")[4] == "#9 merged"
    assert row(out, "shop-worker")[4] != "#9 merged"


def test_the_driver_record_alone_never_shows_a_merged_cell_ac_252_3(w, tick, monkeypatch, capsys):  # AC-252.3
    wt = Waiter(monkeypatch)                          # GitHub: open, waiter dead
    comps = {"shop-api": released("shop-api")}
    comps["shop-api"]["result"]["follow_up_state"] = "merged"     # an old progress file says merged
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert "merged" not in row(out, "shop-api")[4].replace("not merged", "")


def test_a_running_waiter_shows_merging_with_its_log_ac_252_3(w, tick, monkeypatch, capsys):  # AC-252.3
    wt = Waiter(monkeypatch)
    wt.live.add(7001)
    setup(w, monkeypatch, {"shop-api": released("shop-api", log="/logs/fu-api.log")}, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert row(out, "shop-api")[4] == "#9 merging (log /logs/fu-api.log)"


def test_a_waiter_that_ended_without_a_merge_shows_its_last_result_and_the_url_ac_252_3(w, tick, monkeypatch, capsys, tmp_path):  # AC-252.3
    wt = Waiter(monkeypatch)                          # open on GitHub, no live waiter
    log = tmp_path / "fu.log"
    log.write_text("checking\nRED: ci failed on lint\n")
    setup(w, monkeypatch, {"shop-api": released("shop-api", log=str(log))}, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert row(out, "shop-api")[4] == f"#9 not merged: RED: ci failed on lint {url('shop-api')}"


def test_an_unreadable_pr_state_shows_state_unknown_and_the_url_ac_252_3(w, tick, monkeypatch, capsys):  # AC-252.3
    wt = Waiter(monkeypatch, default_state=None)
    setup(w, monkeypatch, {"shop-api": released("shop-api")}, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert row(out, "shop-api")[4] == f"#9 state unknown {url('shop-api')}"


def test_a_component_without_a_follow_up_shows_a_dash_ac_252_3(w, tick, monkeypatch, capsys):  # AC-252.3
    Waiter(monkeypatch)
    comp = released("shop-api")
    comp["result"].update(follow_up=None, follow_up_pid=None, follow_up_log=None)
    setup(w, monkeypatch, {"shop-api": comp}, end={"kind": "done", "at": now()})
    _, out = wait(capsys, w)
    assert row(out, "shop-api")[4] == "-"


# ---------------- AC-252.6 (guard): a follow-up PR that was not opened ----------------

def test_a_follow_up_pr_that_was_not_opened_ends_stopped_naming_it_ac_252_6(w, tick, monkeypatch, capsys):  # AC-252.6
    comp = {"state": "stopped", "clone": "/clones/shop-api", "steps": [step("tag"), step("follow-up", code=1)],
            "result": {"version": "v0.4.0", "commit": COMMIT["shop-api"], "tag_job": "release-image", "follow_up": None, "issues": []},
            "stopped": {"step": "follow-up", "reason": "follow-up PR not opened: git push failed", "lines": ["ERROR: push rejected"]}}
    setup(w, monkeypatch, {"shop-api": comp}, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 1 and re.match(r"STOPPED:", head(out)[0])
    assert "shop-api stopped at follow-up: follow-up PR not opened: git push failed" in "\n".join(out)
