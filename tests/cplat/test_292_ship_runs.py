"""Spec 292 acceptance tests: the ship stops at the open PR (AC-292.11), the run record and the PR texts (AC-292.12).

Seams: the land world of spec 171 (a bare origin, a `gh` stub that answers from real git state) with the fakes of support_292;
the run store of spec 087 (`store`); records passed in as dicts. A person merges: no test lets `gh pr merge` happen.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

import cplat
import evalgate
import land_merge
import runs
import runs_built
import ship
import spec
from land171_world import BRANCH, PR_URL, make_world
from test_ship import SHA, repo  # noqa: F401  (fixture, constant)
from test_ship_no_duplicate_pr_452 import merged  # noqa: F401  (fixture)
from support_292 import SID, World, build_commit, commit, git, mark
from test_runs import clock, mem, stored, store  # noqa: F401  (fixtures, helpers)
from test_runs_report import put, rec, report_json, build  # noqa: F401  (helpers)

ROOT = Path(__file__).resolve().parents[2]


def passed_world(tmp_path, monkeypatch, capsys, *, merge=False):
    """The land world with a one-session branch whose review passed, pushed, and a ship run in phase land."""
    lw = make_world(tmp_path, monkeypatch)
    repo = lw.repo
    monkeypatch.setattr(spec, "repo_shape", lambda root: "library-python")
    p = repo / "docs" / "specs" / SID / "spec.md"
    p.write_text(p.read_text().replace("shape: service-python", "shape: library-python"))
    w = World(tmp_path, monkeypatch, repo)
    mark_branch(repo)
    build_commit(repo)
    rc, out, err = w.drive(capsys)
    assert rc == 0 and out.startswith("PASSED: "), out + err
    git(repo, "push", "-q", "origin", BRANCH)
    st = ship.load_state(repo)
    st.update({"build_path": "one-session", "merge": merge, "phase": "land"})
    ship.save_state(repo, st)
    return lw, w


def mark_branch(repo):
    """The marker commit on the world's existing feature branch (status building, `Build-path: one-session`)."""
    p = repo / "docs" / "specs" / SID / "spec.md"
    p.write_text(p.read_text().replace("status: approved", "status: building"))
    commit(repo, f"docs(spec): start building {SID}\n\nBuild-path: one-session\n")


def pr_state(lw):
    return json.loads((lw.dir / "state.json").read_text())["pr"]["state"]


def merges(lw):
    return [c for c in lw.calls() if c.get("kind") in ("merge-attempt", "merged")]


def land(lw, capsys):
    capsys.readouterr()
    rc = lw.land("ship")
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


# ---------------- AC-292.11: stops at the open PR, a person merges ----------------

@pytest.mark.parametrize("merge", [False, True], ids=["no-merge", "a-continued-run-with-merge-set"])
def test_green_ci_and_a_current_review_end_at_the_open_pr_and_never_merge_ac_292_11(tmp_path, monkeypatch, capsys, merge):  # AC-292.11
    lw, w = passed_world(tmp_path, monkeypatch, capsys, merge=merge)
    rc, out, err = land(lw, capsys)
    assert rc == 0, out + err
    assert re.search(r"ready: \S+ passed CI and the review; a person merges it, then /component:ship 0*7 waits for dev", out)
    assert merges(lw) == []
    assert pr_state(lw) == "OPEN"


def test_a_change_after_the_review_goes_back_to_the_build_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    import onesession_state
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    before = onesession_state.rounds(lw.repo, SID)
    build_commit(lw.repo, 2)
    git(lw.repo, "push", "-q", "origin", BRANCH)
    rc, out, err = land(lw, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1].startswith("back to build: changed after the review (")
    assert merges(lw) == []
    import detached
    monkeypatch.setattr(detached, "cplat_cmd", lambda: ["true"])                         # the detached driver does nothing here
    rc, out, err = w.run(capsys, "submit", SID)                                          # the submit that goes back to the review
    assert rc == 0, out + err
    assert onesession_state.rounds(lw.repo, SID) == before + 1                           # a change after the review is a round


def test_a_doc_only_change_keeps_the_review_current_and_a_check_setting_does_not_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    import onesession_state
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    repo = lw.repo
    assert onesession_state.review_current(repo, SID)
    commit(repo, "docs: a note", {"docs/note.md": "a note\n"})
    assert onesession_state.review_current(repo, SID)
    commit(repo, "chore: change a check setting", {"pyproject.toml": "[tool.coverage.report]\nfail_under = 10\n"})
    assert not onesession_state.review_current(repo, SID)


def test_a_red_ci_goes_back_to_the_build_and_counts_a_round_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    import onesession_state
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    lw.configure(checks={"default": ["fail"]})
    before = onesession_state.rounds(lw.repo, SID)
    rc, out, err = land(lw, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1].startswith("back to build: red CI on ")
    assert onesession_state.rounds(lw.repo, SID) == before + 1
    assert merges(lw) == []


def test_a_red_ci_after_three_rounds_stops_and_leaves_the_pr_open_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    import onesession_state
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    for _ in range(3):
        onesession_state.add_round(lw.repo, SID, "red check")
    lw.configure(checks={"default": ["fail"]})
    rc, out, err = land(lw, capsys)
    assert rc == 1, out + err
    assert "STOPPED: " in out and "not ready" in out
    assert pr_state(lw) == "OPEN" and merges(lw) == []
    assert ship.load_state(lw.repo)["escalated"]


def test_a_conflict_with_main_stops_for_the_person_and_starts_no_replan_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    lw, w = passed_world(tmp_path, monkeypatch, capsys)

    def settle(*args, **kwargs):
        raise land_merge.Unresolvable("conflict", hint=None, paths=("src/app.py",))
    monkeypatch.setattr(land_merge, "settle", settle)
    rc, out, err = land(lw, capsys)
    assert rc == 1, out + err
    assert "STOPPED: conflict with main: a person resolves it (a one-session build is not re-planned)" in out
    st = ship.load_state(lw.repo)
    assert "land_replan" not in st and st["phase"] != "build"


def test_after_the_person_merged_ship_start_goes_on_at_deploy_and_still_never_merges_ac_292_11(merged, monkeypatch):  # AC-292.11
    monkeypatch.setattr(ship, "missing_gitops_token", lambda _repo: False)
    ship.start(merged, "7", True)
    st = ship.load_state(merged)
    st.update({"phase": "done", "pr": "https://github.com/acme/shop-api/pull/3", "merge_sha": SHA, "deployed": f"sha-{SHA}",
               "build_path": "one-session", "merge": False})                       # the run of a person-merged one-session PR
    ship.save_state(merged, st)
    ship.finish(merged)
    f = spec.find(merged, "7").dir / "spec.md"                                      # `done` reached main with the PR
    f.write_text(f.read_text().replace("status: approved", "status: done", 1))
    st = ship.start(merged, "7", None)                                              # /component:ship <id> again
    assert st["phase"] == "deploy" and st["merge_sha"] == SHA and st["pr"].endswith("/pull/3")
    assert st.get("build_path") == "one-session" and st["merge"] is False


def test_a_ship_with_the_option_refuses_merge_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    capsys.readouterr()
    rc = cplat.main(["component", "ship", "--repo", str(lw.repo), "start", SID, "--one-session", "--merge"])
    cap = capsys.readouterr()
    assert rc == 2 and "one-session ship never merges: a person merges the PR" in cap.out + cap.err
    rc = cplat.main(["component", "ship", "--repo", str(lw.repo), "start", SID, "--merge"])      # the run is a one-session run
    cap = capsys.readouterr()
    assert rc == 2 and "one-session ship never merges: a person merges the PR" in cap.out + cap.err
    assert ship.load_state(lw.repo)["merge"] is False


def test_pr_open_refuses_a_one_session_branch_without_a_current_review_ac_292_11(tmp_path, monkeypatch, capsys):  # AC-292.11
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo)
    build_commit(repo)
    body = repo / "body.md"
    body.write_text("## Summary\n\nA change.\n")
    capsys.readouterr()
    rc = cplat.main(["pr", "open", "--repo", str(repo), "--spec", SID, "--title", "feat(app): is_adult",
                     "--body-file", str(body)])
    cap = capsys.readouterr()
    assert rc == 2 and re.search(r"not ready: checks and review have not passed for [0-9a-f]{7}", cap.out + cap.err)


def test_the_commands_say_that_a_person_merges_ac_292_11():  # AC-292.11
    ship_md = (ROOT / "plugins/component/commands/ship.md").read_text()
    assert "--one-session" in ship_md and "person merges" in ship_md


# ---------------- AC-292.12: the path in the run record, the report and the PR ----------------

def test_a_build_without_the_option_records_role_agents_ac_292_12(tmp_path, monkeypatch, store, capsys):  # AC-292.12
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch)
    assert runs.main(["begin", "build", "--spec", SID, "--dir", str(repo)]) == 0
    assert "continues: one-session build" not in capsys.readouterr().out
    assert runs.main(["end", "--outcome", "done", "--dir", str(repo)]) == 0
    (r,) = stored(store)
    assert r.get("build_path") == "role-agents"


def test_a_build_on_a_one_session_branch_records_one_session_and_says_it_continues_ac_292_12(tmp_path, monkeypatch, store, capsys):  # AC-292.12
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo)
    assert runs.main(["begin", "build", "--spec", SID, "--dir", str(repo)]) == 0
    assert "continues: one-session build" in capsys.readouterr().out
    assert runs.main(["end", "--outcome", "done", "--dir", str(repo)]) == 0
    (r,) = stored(store)
    assert r.get("build_path") == "one-session"


def paths_dataset(store):
    def cost(usd):
        return {"usage": {"totals": {"cost_usd": usd, "cost_complete": True}}}
    one = {"build_path": "one-session"}
    put(store, rec("o1", "2026-10-20T10:00:00Z", kind="build", phases=[build(600)], **one, **cost(2.0),
                   one_session={"rounds": 1, "outcome": "passed"}))
    put(store, rec("o2", "2026-10-21T10:00:00Z", kind="build", phases=[build(1200)], outcome="escalated", **one, **cost(4.0),
                   escalation={"reason": "after 3 rounds", "cause": "code"}, one_session={"rounds": 3, "outcome": "stopped"}))
    def fixes(n):
        return {"agents": [{"agent": "coder", "events": [{"kind": "fix-round", "cause": "test"} for _ in range(n)]}]}
    put(store, rec("a1", "2026-10-22T10:00:00Z", kind="build", phases=[build(3000)], build_path="role-agents", **cost(10.0), **fixes(2)))
    put(store, rec("a2", "2026-10-23T10:00:00Z", kind="ship", phases=[build(3600)], **cost(12.0), **fixes(1)))   # no field: an old record


def test_the_report_shows_runs_cost_minutes_rounds_and_stops_for_each_path_ac_292_12(store, clock, capsys):  # AC-292.12
    paths_dataset(store)
    data = report_json(capsys).get("build_paths")
    assert data is not None, "the report has no build_paths key yet (spec 292)"
    one, role = data["one-session"], data["role-agents"]
    assert (one["runs"], one["cost_usd"], one["cost_median_usd"], one["fix_rounds_avg"], one["stops"]) == (2, 6.0, 3.0, 2.0, 1)
    assert one["minutes_median"] == 15
    assert (role["runs"], role["cost_usd"], role["cost_median_usd"], role["stops"]) == (2, 22.0, 11.0, 0)
    assert role["minutes_median"] == 55 and role["fix_rounds_avg"] == 1.5                # from the phases and the fix-round events
    assert runs.main(["report"]) == 0
    text = capsys.readouterr().out
    assert "Build paths:" in text
    assert re.search(r"^ {2}one-session: runs 2, cost USD 6(\.0+)? \(median 3(\.0+)?\), minutes median 15", text, re.M)
    assert re.search(r"^ {2}role-agents: runs 2, cost USD 22(\.0+)? \(median 11(\.0+)?\)", text, re.M)


def test_the_pr_body_loses_the_tests_first_line_and_names_path_rounds_and_fault_check_ac_292_12(tmp_path):  # AC-292.12
    import onesession_state
    body = ("## Summary\n\nA change.\n\n## Checklist\n\n- [x] Acceptance tests were written from the approved spec before the code\n"
            "- [x] Tests pass\n")
    out = onesession_state.pr_body(body, 2, "fault check: 3 of 3 faults tried, 3 caught")
    assert "Acceptance tests were written from the approved spec before the code" not in out  # interface: the PR template line that design.md says pr_body removes
    assert "- [x] Tests pass" in out
    assert ("- [x] Built in one session: tests were written with the code; checks, a fault check and an independent review "
            "judged them") in out
    assert "**Build path:** one-session, rounds 2 of 3 · fault check: 3 of 3 faults tried, 3 caught" in out
    unchecked = onesession_state.pr_body(body.replace("[x] Acceptance", "[ ] Acceptance"), 1, "x")
    assert "Acceptance tests were written" not in unchecked  # interface: the PR template line, unchecked form (design.md pr_body)


TEMPLATE = ("## Summary\n\nA change.\n\n## Checklist\n\n"
            "- [x] Acceptance tests were written from the approved spec before the code\n"
            "- [x] Tests pass\n")


def assert_one_session_body(body):
    assert "Acceptance tests were written from the approved spec before the code" not in body  # interface: the template line pr_body removes
    assert "**Build path:** one-session, rounds 0 of 3" in body
    assert "Changed tests and checks" in body                                          # the table of verification.md


def test_ship_pr_passes_the_body_through_pr_body_ac_292_12(tmp_path, monkeypatch, capsys):  # AC-292.12
    lw, w = passed_world(tmp_path, monkeypatch, capsys)
    seen = []
    real = ship.gh

    def gh(args, *, cwd, check=True):
        if args[:2] == ["pr", "create"]:
            seen.append((Path(cwd) / args[args.index("--body-file") + 1]).read_text())
            return PR_URL + "\n"
        return real(args, cwd=cwd, check=check)
    monkeypatch.setattr(ship, "gh", gh)
    st = ship.load_state(lw.repo)
    st["phase"] = "pr"
    st.pop("pr", None)
    ship.save_state(lw.repo, st)
    body = lw.repo / ".git" / "PR_BODY.md"
    body.write_text(TEMPLATE)
    ship.open_pr(lw.repo, "feat(app): is_adult", body)
    assert len(seen) == 1
    assert_one_session_body(seen[0])


def test_pr_open_passes_the_body_through_pr_body_ac_292_12(tmp_path, monkeypatch, capsys):  # AC-292.12
    import pr_open
    from support_292 import World, make_repo
    repo = make_repo(tmp_path, monkeypatch)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo)
    rc, out, err = w.drive(capsys)
    assert rc == 0, out + err
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    git(repo, "remote", "add", "origin", str(origin))
    seen = []

    def fake_run(cmd, *, cwd=None, check=True, **kw):
        c = list(cmd)
        if c[:3] == ["gh", "pr", "create"]:
            seen.append((Path(cwd or ".") / c[c.index("--body-file") + 1]).read_text())
            return subprocess.CompletedProcess(cmd, 0, PR_URL + "\n", "")
        if c[:3] == ["gh", "pr", "list"]:
            return subprocess.CompletedProcess(cmd, 0, "[]", "")
        if c[0] == "gh" or c[:2] == ["git", "push"]:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.run(c, cwd=cwd, capture_output=True, text=True)
    monkeypatch.setattr(pr_open, "run", fake_run)
    body = tmp_path / "body.md"
    body.write_text(TEMPLATE)
    rc = cplat.main(["pr", "open", "--repo", str(repo), "--spec", SID, "--title", "feat(app): is_adult", "--body-file", str(body)])
    assert rc == 0, capsys.readouterr()
    assert len(seen) == 1
    assert_one_session_body(seen[0])


def test_how_this_was_built_names_the_path_and_never_claims_tests_first_ac_292_12(tmp_path, monkeypatch):  # AC-292.12
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch)
    record = {"run_id": "r1", "kind": "build", "spec": SID, "build_path": "one-session",
              "one_session": {"rounds": 2, "outcome": "passed"}}
    text = runs_built.render(runs_built.collect(record, repo))
    assert "Build path: one-session, rounds 2 of 3" in text
    assert "acceptance tests first" not in text.lower() and "before the code" not in text.lower()


def test_a_one_session_record_is_known_by_either_field_ac_292_12():  # AC-292.12
    import onesession_state
    assert onesession_state.is_one_session_record({"build_path": "one-session"})
    assert onesession_state.is_one_session_record({"kind": "benchmark", "benchmark": {"build_path": "one-session"}})
    assert not onesession_state.is_one_session_record({"build_path": "role-agents"})
    assert not onesession_state.is_one_session_record({"kind": "build"})


def bench(workflow, commit_sha, **extra):                                                # a benchmark record of version 1.0.1
    return {"kind": "benchmark", "outcome": "done", "platform_version": "1.0.1", "run_id": f"r-{workflow}",
            "ended_at": "2026-11-07T10:00:00Z", "usage": {"totals": {"input": 1_000_000}},
            "benchmark": {"workflow": workflow, "plugins": {"commit": commit_sha, "dirty": False},
                          "grade": {"passed": 3, "total": 3, "failing": [], "commit": "a" * 40, "error": None}, **extra}}


def test_a_one_session_run_never_counts_for_the_release_gate_ac_292_12():  # AC-292.12
    w = evalgate.WORKFLOWS[0]
    sha = "a" * 40

    def failures(record):
        return evalgate.verdict_runs([record], head_tree="T", tree_of=lambda c: "T", baseline_version="1.0.0", workflows=(w,))[0]
    assert not any("0 of 1 graded runs" in f for f in failures(bench(w, sha)))
    assert any("0 of 1 graded runs" in f for f in failures(bench(w, sha, build_path="one-session")))
    assert any("0 of 1 graded runs" in f for f in failures({**bench(w, sha), "build_path": "one-session"}))


def test_a_one_session_run_is_not_in_the_token_baseline_ac_292_12():  # AC-292.12
    w, sha = evalgate.WORKFLOWS[0], "a" * 40

    def baseline(tokens, **extra):
        rec = bench(w, sha)
        return {**rec, "platform_version": "1.0.0", "usage": {"totals": {"input": tokens}},
                "benchmark": {"workflow": w, **extra}}
    last = {**bench(w, sha), "usage": {"totals": {"input": 2_000_000}}}
    normal = [baseline(1_000_000) for _ in range(3)]
    one_session = [baseline(10_000_000, build_path="one-session") for _ in range(5)]     # they would lift the median to 10 million
    fails = evalgate.verdict_runs([last, *normal, *one_session], head_tree="T", tree_of=lambda c: "T",
                                  baseline_version="1.0.0", workflows=(w,))[0]
    assert any("median of 1,000,000 (3 run(s))" in f for f in fails), fails


def test_a_one_session_run_does_not_move_the_model_diff_ac_292_12():  # AC-292.12
    from support281 import NEW, OLD, base_bench, ids, real_run
    old_ref = base_bench("build", ids(OLD))
    plain = evalgate.model_diff([old_ref, real_run(ids(NEW))], "1.0.0")[1]
    assert [c.family for c in plain] == ["sonnet"]                                       # the same run, not on this path: a change
    on_path = {**real_run(ids(NEW)), "build_path": "one-session"}
    assert evalgate.model_diff([old_ref, on_path], "1.0.0")[1] == []


def test_a_ship_start_records_the_path_on_its_run_ac_292_12(tmp_path, monkeypatch, store, clock, capsys):  # AC-292.12
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: work\n")
    commit(repo, "chore: copier answers")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert cplat.main(["component", "ship", "--repo", str(repo), "start", SID, "--one-session"]) == 0
    ship.set_phase(repo, "done")
    ship.finish(repo)
    assert [r.get("build_path") for r in stored(store) if r["kind"] == "ship"] == ["one-session"]


def test_a_ship_start_without_the_option_records_role_agents_ac_292_12(tmp_path, monkeypatch, store, clock, capsys):  # AC-292.12
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    (repo / ".copier-answers.yml").write_text("_src_path: gh:ika100/sdlc-foundry/templates/service-python\nproject_name: work\n")
    commit(repo, "chore: copier answers")
    assert cplat.main(["component", "ship", "--repo", str(repo), "start", SID]) == 0
    ship.set_phase(repo, "done")
    ship.finish(repo)
    assert [r.get("build_path") for r in stored(store) if r["kind"] == "ship"] == ["role-agents"]


def test_test_diff_refuses_a_one_session_branch_without_a_base_design_note_4(tmp_path, monkeypatch, capsys):
    # design note 4 of spec 292 (not a criterion): the fallback would report the builder's new tests as changed ones
    from support_292 import make_repo
    repo = make_repo(tmp_path, monkeypatch)
    mark(repo)
    build_commit(repo)
    capsys.readouterr()
    rc = cplat.main(["spec", "--repo", str(repo), "test-diff"])
    cap = capsys.readouterr()
    assert rc == 2
    assert f"ERROR: no base: {SID} is built on the one-session path; its review judges changed tests" in cap.err
