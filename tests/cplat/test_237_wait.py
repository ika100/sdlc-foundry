"""Spec 237 acceptance tests: `cplat system release wait` (AC-237.6), as design.md "`cplat system release wait`" describes it.

Seams: the scripted clock of spec 143 (`waits.now` / `waits.sleep`; each sleep applies the next scripted change), `sysrelease.alive`, and
the two files under the gitops repo's git dir (state and the driver's progress file), which a test writes itself in the design's format.
"""
import datetime as dt
import re

import pytest

import cplat
import sysrelease  # noqa: F401  (loaded with the file: cplat imports these lazily, and a later import may read another
import sysrelease_driver  # noqa: F401  checkout's files on a shared CI runner, #1384)
import sysrelease_followup  # noqa: F401
import sysrelease_wait  # noqa: F401
from support237 import COMMIT, World, mod, now, step, wait_clock

RESULTS = ("DONE:", "STOPPED:", "WAIT:", "TIMEOUT:")


@pytest.fixture()
def w(tmp_path):
    return World(tmp_path)


@pytest.fixture()
def tick(monkeypatch):
    return wait_clock(monkeypatch)


def released(name, **over):
    r = {"state": "released", "clone": f"/clones/{name}", "steps": [step("target"), step("tag")], "stopped": None,
         "result": {"version": "v0.4.0", "commit": COMMIT[name], "tag_job": "release-image",
                    "follow_up": f"https://github.com/acme/{name}/pull/9", "follow_up_state": "merged", "issues": ["#42", "#7"]}}
    r.update(over)
    return r


def stopped_after_tag(name):
    return {"state": "stopped", "clone": f"/clones/{name}", "steps": [step("tag"), step("follow-up", code=1)],
            "result": {"version": "v0.4.0", "commit": COMMIT[name], "tag_job": "release-image", "follow_up": None, "issues": []},
            "stopped": {"step": "follow-up", "reason": "follow-up PR not opened: git push failed", "lines": ["ERROR: push rejected"]}}


def stopped_at(name, at, reason, lines):
    return {"state": "stopped", "clone": f"/clones/{name}", "steps": [step(at, code=1)], "result": None,
            "stopped": {"step": at, "reason": reason, "lines": lines}}


def running(name, at):
    return {"state": "running", "clone": f"/clones/{name}", "steps": [step(at, code=0)], "result": None, "stopped": None}


def setup(w, monkeypatch, comps, end=None, alive=True, skipped=()):
    s = mod("sysrelease")
    monkeypatch.setattr(s, "alive", lambda pid: alive)
    w.write_state([w.entry(n) for n in comps], skipped=skipped)
    w.write_progress(comps, end=end)


def wait(capsys, w, *args):
    capsys.readouterr()
    rc = cplat.main(["system", "release", "wait", "--repo", str(w.gitops), *args])
    cap = capsys.readouterr()
    return rc, cap.out.splitlines()


def results(out):
    return [ln for ln in out if ln.startswith(RESULTS)]


def test_without_a_recorded_driver_the_wait_exits_1_at_once_naming_the_start_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    mod("sysrelease")
    rc, out = wait(capsys, w)
    assert rc == 1 and len(out) == 1 and "cplat system release" in out[0]
    assert tick.slept == 0


def test_a_state_without_a_driver_exits_1_at_once_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    mod("sysrelease")
    w.write_state([], driver=False)
    rc, out = wait(capsys, w)
    assert rc == 1 and len(out) == 1 and "cplat system release" in out[0] and tick.slept == 0


def test_done_prints_one_result_and_the_report_table_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    comps = {"shop-api": released("shop-api"), "shop-worker": released("shop-worker")}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()}, skipped=[{"name": "shop-web", "reason": "nothing new since v0.2.0"}])
    rc, out = wait(capsys, w)
    assert rc == 0
    assert len(results(out)) == 1 and results(out)[0].startswith("DONE:")
    rows = {ln.split("|")[1].strip(): [c.strip() for c in ln.split("|")[2:-1]] for ln in out if ln.startswith("| ") and "---" not in ln}
    assert rows["Component"] == ["Version", "Tagged commit", "Tag image job", "Follow-up PR", "Issues closed"]
    assert rows["shop-api"] == ["v0.4.0", COMMIT["shop-api"][:7], "release-image", "#9 merged", "#42, #7"]
    assert rows["shop-worker"][0] == "v0.4.0"
    assert rows["shop-web"][0] == "skipped" and "nothing new since v0.2.0" in rows["shop-web"][-1]
    assert tick.slept == 0                                  # an end that is already there is no wait


def test_stopped_prints_the_table_and_each_stopped_components_step_lines_and_log_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    comps = {"shop-api": released("shop-api"),
             "shop-worker": stopped_at("shop-worker", "wait-commit", "RED: ci failed on bbbbbbb", ["RED: ci failed on bbbbbbb"])}
    setup(w, monkeypatch, comps, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    assert rc == 1
    assert len(results(out)) == 1 and results(out)[0].startswith("STOPPED:")
    text = "\n".join(out)
    assert "shop-worker stopped at wait-commit: RED: ci failed on bbbbbbb" in text
    assert "  RED: ci failed on bbbbbbb" in out                # the step's lines, indented two spaces
    assert "log: /logs/driver.log" in text
    assert any(ln.startswith("| shop-api | v0.4.0 |") for ln in out)        # the finished component is listed as released
    assert any(ln.startswith("| shop-worker | stopped at wait-commit |") for ln in out)


def test_a_component_stopped_after_the_tag_shows_what_it_reached_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    setup(w, monkeypatch, {"shop-api": stopped_after_tag("shop-api")}, end={"kind": "done", "at": now()})
    rc, out = wait(capsys, w)
    row = next(ln for ln in out if ln.startswith("| shop-api |"))
    assert rc == 1 and "v0.4.0" in row and COMMIT["shop-api"][:7] in row and "release-image" in row
    assert "shop-api stopped at follow-up: follow-up PR not opened: git push failed" in "\n".join(out)


def test_a_dead_driver_without_an_end_is_a_stop_with_the_last_step_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    setup(w, monkeypatch, {"shop-api": running("shop-api", "wait-commit")}, alive=False)
    rc, out = wait(capsys, w)
    assert rc == 1 and len(results(out)) == 1 and results(out)[0].startswith("STOPPED:")
    assert "shop-api stopped at wait-commit: the release driver ended without a result" in "\n".join(out)
    assert tick.slept == 0


def test_a_step_during_the_call_ends_it_with_wait_and_exit_0_within_the_timeout_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    comps = {"shop-api": running("shop-api", "wait-commit")}
    setup(w, monkeypatch, comps)

    def progress():
        comps["shop-api"]["steps"].append(step("tag", code=0))
        w.write_progress(comps)

    tick.script = [lambda: None, progress]
    rc, out = wait(capsys, w, "--timeout", "60")
    assert rc == 0 and len(results(out)) == 1 and results(out)[0].startswith("WAIT:")
    assert any(re.fullmatch(r"\d\d:\d\d:\d\d shop-api: tag -> exit 0", ln) for ln in out)     # the step that ended during the call
    assert tick.slept <= 70


def test_no_step_during_the_call_ends_with_timeout_exit_2_naming_component_and_step_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    setup(w, monkeypatch, {"shop-api": running("shop-api", "wait-commit"), "shop-worker": running("shop-worker", "gates")})
    rc, out = wait(capsys, w, "--timeout", "60")
    assert rc == 2 and len(results(out)) == 1
    line = results(out)[0]
    assert line.startswith("TIMEOUT:") and "shop-api at wait-commit" in line and "shop-worker at gates" in line
    assert "/logs/driver.log" in line
    assert 60 <= tick.slept <= 70


def test_timeout_reports_the_time_since_the_drivers_last_step_not_the_call_length_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    def aged(name, at, minutes):
        stamp = (dt.datetime.now() - dt.timedelta(minutes=minutes)).isoformat(timespec="seconds")
        c = running(name, at)
        c["steps"][0].update(at=stamp, ended=stamp)
        return c

    # the driver's last step (of either component) ended 30 minutes ago; the other one's 45 minutes ago
    setup(w, monkeypatch, {"shop-api": aged("shop-api", "wait-commit", 30), "shop-worker": aged("shop-worker", "gates", 45)})
    rc, out = wait(capsys, w, "--timeout", "60")
    assert rc == 2 and len(results(out)) == 1
    line = results(out)[0]
    assert line.startswith("TIMEOUT:") and "shop-api at wait-commit" in line
    m = re.search(r"no driver step for (\d+) min", line)
    assert m and 30 <= int(m.group(1)) <= 31, line          # 30 min since the last step, not the 60 s the call ran


def test_the_default_timeout_is_540_seconds_ac_237_6(w, tick, monkeypatch, capsys):  # AC-237.6
    setup(w, monkeypatch, {"shop-api": running("shop-api", "wait-commit")})
    rc, out = wait(capsys, w)
    assert rc == 2 and results(out)[0].startswith("TIMEOUT:")
    assert 540 <= tick.slept <= 550


def _row_of(out, name):
    return [c.strip() for c in next(ln for ln in out if ln.startswith(f"| {name} |")).split("|")[1:-1]]


def test_a_follow_up_pr_left_open_shows_open_with_the_reason_and_its_url_issue_1384(w, tick, monkeypatch, capsys):  # issue #1384
    r = released("shop-api")
    r["result"]["follow_up_state"] = "open: RED: ci failed on the PR"
    setup(w, monkeypatch, {"shop-api": r}, end={"kind": "done", "at": now()})
    real = mod("core").run

    def no_gh(cmd, **kw):
        assert cmd[0] != "gh", "a recorded state needs no gh call"
        return real(cmd, **kw)
    monkeypatch.setattr("core.run", no_gh)
    rc, out = wait(capsys, w)
    assert _row_of(out, "shop-api")[4] == "#9 open: RED: ci failed on the PR https://github.com/acme/shop-api/pull/9"


@pytest.mark.parametrize("answer, cell", [
    ((0, '{"state": "MERGED", "mergedAt": "2026-12-10T06:39:13Z"}'), "#9 merged"),
    ((0, '{"state": "OPEN", "mergedAt": null}'), "#9 open https://github.com/acme/shop-api/pull/9"),
    ((1, ""), "#9 state unknown https://github.com/acme/shop-api/pull/9"),
])
def test_an_unrecorded_follow_up_state_is_read_with_one_gh_call_issue_1384(w, tick, monkeypatch, capsys, answer, cell):  # issue #1384
    r = released("shop-api")
    del r["result"]["follow_up_state"]                      # a progress file written before the driver recorded the state
    setup(w, monkeypatch, {"shop-api": r}, end={"kind": "done", "at": now()})
    calls, real = [], mod("core").run

    def fake_run(cmd, **kw):
        if cmd[0] != "gh":
            return real(cmd, **kw)
        calls.append(cmd)
        return __import__("subprocess").CompletedProcess(cmd, answer[0], answer[1], "")
    monkeypatch.setattr("core.run", fake_run)
    rc, out = wait(capsys, w)
    assert _row_of(out, "shop-api")[4] == cell
    assert calls == [["gh", "pr", "view", "https://github.com/acme/shop-api/pull/9", "--json", "state,mergedAt"]]
