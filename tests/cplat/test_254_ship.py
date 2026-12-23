"""Spec 254 acceptance tests: the ship joins the background land before its first push of `feature/<id>` and reports a stop as `STOPPED:`
(AC-254.5, AC-254.7, AC-254.8).

Two worlds: test_ship_pr_126's (fake `git push`, `devbox run ci` and `gh`; the join is replaced to see where it runs) and land171_world's
(real git against a bare origin; the join is the real one, the land is the `Bg` seams of support254).
"""
import json

import pytest

import ship
from land171_world import make_world
from support237 import mod
from support254 import SPEC_ID, URL, Bg, git, isolate, started, stop_record, write_log
from test_ship_pr_126 import BODY, TITLE, world as pr_world  # noqa: F401  (fixture)
from test_ship_pr_126 import repo  # noqa: F401  (fixture)


# ---------------- AC-254.5: the join comes before the local CI and the push ----------------

def test_the_join_runs_before_the_local_ci_and_the_first_push_ac_254_5(pr_world, monkeypatch):  # AC-254.5
    j = mod("spec_land_join")
    seen = []
    monkeypatch.setattr(j, "join", lambda root, spec_id, **kw: seen.append(spec_id) or pr_world.events.append(("join",)) or ["joined"])
    pr_world.change("docs/guide.md")
    assert pr_world.pr() == 0
    assert seen == ["007-price-alerts"]
    assert [e[0] for e in pr_world.events] == ["join", "ci", "push"]


def test_a_stopped_join_in_pr_pushes_nothing_prints_stopped_and_exits_1_ac_254_7(pr_world, monkeypatch, capsys):  # AC-254.7
    j = mod("spec_land_join")
    reason = f"spec PR {URL} did not land: RED: 1 of 3 check(s) failed on x"

    def stopped(root, spec_id, **kw):
        raise j.Stopped(reason)
    monkeypatch.setattr(j, "join", stopped)
    pr_world.change("docs/guide.md")
    head = git(pr_world.repo, "rev-parse", "HEAD")
    assert pr_world.pr() == 1
    assert f"STOPPED: {reason}" in capsys.readouterr().out.splitlines()
    assert [e[0] for e in pr_world.events if e[0] in ("ci", "push")] == []
    assert not pr_world.gh.has("pr", "create") and git(pr_world.repo, "rev-parse", "HEAD") == head
    assert reason in json.dumps(ship.load_state(pr_world.repo))          # escalated, so that `cplat next` shows the stop


# ---------------- the real join in the ship (land171's world) ----------------

@pytest.fixture()
def lw(tmp_path, monkeypatch):
    isolate(monkeypatch, tmp_path)
    w = make_world(tmp_path, monkeypatch)
    w.bg = Bg(monkeypatch)
    w.local_commit("plan.txt", "the plan\n", "docs(plan): the plan")
    w.rec = started(w.repo, w.bg)
    return w


def ship_cmd(w, *argv):
    return ship.main(["--repo", str(w.repo), *argv])


def not_merged(w, tmp_path, text="waiting\nRED: 1 of 3 check(s) failed on x\n"):
    w.bg.live.clear()
    path = w.repo / ".git" / "cplat-spec-land" / f"{SPEC_ID}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "log": write_log(tmp_path, text)}))


def test_a_spec_pr_that_did_not_land_stops_the_build_pr_with_the_exact_line_ac_254_7(lw, tmp_path, capsys):  # AC-254.7
    not_merged(lw, tmp_path)
    before = lw.pr_head()
    body = lw.repo / ".pr-body.md"
    body.write_text(BODY)
    head = git(lw.repo, "rev-parse", "HEAD")
    assert ship_cmd(lw, "pr", "--title", TITLE, "--body-file", str(body)) == 1
    out = capsys.readouterr().out.splitlines()
    assert f"STOPPED: spec PR {URL} did not land: RED: 1 of 3 check(s) failed on x" in out
    assert lw.pr_head() == before and git(lw.repo, "rev-parse", "HEAD") == head      # nothing pushed, local commits kept
    assert lw.devbox_runs() == []                                                    # not even the local CI ran


def test_the_land_phase_does_not_push_local_commits_before_the_join_ac_254_5(lw, tmp_path, capsys):  # AC-254.5
    not_merged(lw, tmp_path)
    before = lw.pr_head()
    lw.local_commit("more.txt", "more\n", "feat: more work")
    assert lw.land("ship") == 1
    assert f"STOPPED: spec PR {URL} did not land: RED: 1 of 3 check(s) failed on x" in capsys.readouterr().out.splitlines()
    assert lw.pr_head() == before and lw.events("merged") == []


# ---------------- AC-254.8: the next step of the ship stops ----------------

def test_a_phase_change_after_the_spec_changed_stops_with_the_reason_ac_254_8(lw, capsys):  # AC-254.8
    stop_record(lw.repo, SPEC_ID, f"spec {SPEC_ID} changed while landing: approve it again")
    phase = ship.load_state(lw.repo)["phase"]
    assert ship_cmd(lw, "phase", "deploy") == 1
    assert f"STOPPED: spec {SPEC_ID} changed while landing: approve it again" in capsys.readouterr().out.splitlines()
    assert ship.load_state(lw.repo)["phase"] == phase


def test_a_phase_change_while_the_land_runs_is_not_blocked_ac_254_8(lw):  # AC-254.8  (guard: no stop without a change)
    assert ship_cmd(lw, "phase", "deploy") == 0
    assert ship.load_state(lw.repo)["phase"] == "deploy"
