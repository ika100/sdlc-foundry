"""Spec 266 amendment (#1662): files that no task lists (AC-266.8, AC-266.9, AC-266.10).

The world is the land world of spec 171 with the plan of spec 266 (support_266.py: tasks t1 = f.txt and t2 = work.txt, both done).
Everything is reached through `cplat` (the land, `component build ...`) and the ship state file, except the two unit tests of
`land_specfiles`, whose names come from design.md (imported inside the test, so a missing module fails that test only).
"""
import json

import pytest

import spec
from land171_world import git, make_world
from land184_world import on_branch, on_main, seed, show
from support_266 import (PLAN, SPEC_DIR, architect, back_line, build, clean_checkout, committed_tasks, commits_of, conflict_in_f,
                         conflict_in_unowned, feature_commit, go_back, is_ancestor, land, planned, start_replan, state, task_ids,
                         tasks)
from test_spec import SPEC

MANIFEST = "tests/cplat/fixtures/gates/manifest.yml"
SCRIPT = "scripts/gate-samples.py"
SPEC_MD = f"{SPEC_DIR}/spec.md"
PLAN_MD = f"{SPEC_DIR}/plan.md"

# a stand-in for scripts/gate-samples.py: `check` fails until the manifest says it was restamped; `restamp` appends that line,
# or refuses (exit 1, a real capture is needed) when GATE_REFUSE is set; every call is logged to $GATE_LOG
GATE_SCRIPT = '''import os, pathlib, sys

args = sys.argv[1:]
manifest = pathlib.Path(__file__).resolve().parent.parent / "tests/cplat/fixtures/gates/manifest.yml"
if os.environ.get("GATE_LOG"):
    with open(os.environ["GATE_LOG"], "a") as f:
        f.write(" ".join(args) + "\\n")
if args[:1] == ["check"]:
    sys.exit(0 if "restamped: yes" in manifest.read_text() else 1)
if args[:1] == ["restamp"]:
    if os.environ.get("GATE_REFUSE"):
        sys.stderr.write("the workflow change touches a scan line: a real capture is needed\\n")
        sys.exit(1)
    manifest.write_text(manifest.read_text() + "restamped: yes\\n")
    sys.exit(0)
sys.exit(2)
'''


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return make_world(tmp_path, monkeypatch)


def read_spec(root) -> str:
    return (root / SPEC_MD).read_text()


def branch_spec(world, edit, msg="docs(spec): the branch's change") -> None:
    feature_commit(world, {SPEC_MD: edit(read_spec(world.repo))}, msg)


def main_spec(world, edit, msg="docs(spec): main's change") -> None:
    git(world.other, "pull", "-q", "--ff-only", "origin", "main")
    world.other_commit({SPEC_MD: edit(read_spec(world.other))}, msg)


def count(text: str, line: str) -> int:
    return text.splitlines().count(line)


def merged_text(world, path: str) -> str:
    (merged,) = world.events("merged")
    text = show(world, merged["head"], path)
    assert text is not None, f"{path} is not in the merged head"
    return text


def plan_tasks(text: str) -> dict[str, dict]:
    import yaml
    return {t["id"]: t for t in yaml.safe_load(text.split("---\n", 2)[1])["tasks"]}


# ---------------- AC-266.8: the spec's own spec.md and plan.md are settled by code ----------------

def test_a_conflict_in_the_changelog_of_the_own_spec_is_settled_without_a_re_plan(world, capsys):  # AC-266.8
    planned(world)
    branch_spec(world, lambda t: t.replace("status: approved", "status: building") + "- 2026-12-01 building\n")
    main_spec(world, lambda t: t.replace("- SMS\n", "- SMS\n- Push\n", 1) + "- 2026-12-02 reworded by someone\n")
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    assert "back to build" not in out and len(world.events("merged")) == 1 and "land_replan" not in state(world)
    text = merged_text(world, SPEC_MD)
    assert "- Push" in text.splitlines()                                      # the approved text is main's
    assert "status: building" in text.splitlines() and "status: approved" not in text    # the status is this run's
    assert count(text, "- 2026-12-01 building") == 1 and count(text, "- 2026-12-02 reworded by someone") == 1
    assert count(text, "- 2026-10-01 created") == 1
    assert not [ln for ln in text.splitlines() if ln.startswith(("<<<<<<<", "=======", ">>>>>>>"))]


def test_a_conflict_in_the_done_marks_of_the_own_plan_is_settled_without_a_re_plan(world, capsys):  # AC-266.8
    open_plan = PLAN.replace(", done: true", "").format(hash=spec.read(world.repo / SPEC_DIR).ac_hash())
    seed(world, {PLAN_MD: open_plan})
    planned(world)                                                            # the branch marks t1 and t2 done
    git(world.other, "pull", "-q", "--ff-only", "origin", "main")
    main_plan = (world.other / PLAN_MD).read_text()
    assert "files: [f.txt]" in main_plan
    world.other_commit({PLAN_MD: main_plan.replace("files: [f.txt]", "files: [f.txt, g.txt]", 1)}, "docs(plan): main lists g.txt")
    rc, out, err = land(world, capsys)
    assert rc == 0, out + err
    assert "back to build" not in out and len(world.events("merged")) == 1 and "land_replan" not in state(world)
    merged = plan_tasks(merged_text(world, PLAN_MD))
    assert merged["t1"]["files"] == ["f.txt", "g.txt"]                       # main's text of the task
    assert merged["t1"].get("done") is True and merged["t2"].get("done") is True    # this run's done marks
    assert "<<<<<<<" not in merged_text(world, PLAN_MD)


def test_a_spec_conflict_beside_a_task_conflict_re_plans_only_the_task(world, capsys):  # AC-266.8
    conflict_in_f(world)
    branch_spec(world, lambda t: t + "- 2026-12-01 building\n")
    main_spec(world, lambda t: t + "- 2026-12-02 reworded by someone\n")
    rc, out, err = land(world, capsys)
    assert rc == 3, out + err
    assert out.rstrip().splitlines()[-1] == back_line("f.txt")               # the own spec.md is not a conflicting path
    clean_checkout(world)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert task_ids(out) == ["t1"] and "spec.md" not in "".join(ln for ln in out.splitlines() if ln.startswith("REOPENED"))
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    text = read_spec(world.repo)
    assert count(text, "- 2026-12-01 building") == 1 and count(text, "- 2026-12-02 reworded by someone") == 1
    assert "status: building" in text.splitlines()
    assert not [ln for ln in text.splitlines() if ln.startswith(("<<<<<<<", "=======", ">>>>>>>"))]
    assert committed_tasks(world.repo)["t2"]["done"] is True


def test_both_sides_changing_the_approved_text_stops_naming_the_criteria(world, capsys):  # AC-266.8
    branch_spec(world, lambda t: t.replace("then an email is sent.", "then two emails are sent.", 1))
    planned(world)                                                            # the plan is written for the branch's criteria
    main_spec(world, lambda t: t.replace("then an email is sent.", "then an email and a push are sent.", 1))
    tip, head = git(world.repo, "rev-parse", "HEAD"), world.pr_head()
    rc, out, err = land(world, capsys)
    assert rc == 1, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1, out + err
    assert "AC-007.1" in stops[0] and "AC-007.2" not in stops[0]
    assert "conflicts with" not in stops[0] and "back to build" not in out        # a person's decision, never a re-plan
    st = state(world)
    assert st["cause"] == "decision" and st["phase"] == "land" and "AC-007.1" in st["escalated"]
    assert "land_replan" not in st
    assert world.events("merged") == [] and git(world.repo, "rev-parse", "HEAD") == tip and world.pr_head() == head
    clean_checkout(world)


def test_land_specfiles_keeps_both_changelog_lines_and_the_status_of_the_run():  # AC-266.8
    import land_specfiles
    base = SPEC.format(status="approved", questions="None.")
    ours = base.replace("status: approved", "status: building") + "- 2026-12-01 building\n"
    theirs = base.replace("- SMS\n", "- SMS\n- Push\n", 1) + "- 2026-12-02 reworded\n"
    merged = land_specfiles.merge_spec(base, ours, theirs).splitlines()
    assert "status: building" in merged and "- Push" in merged
    assert merged.count("- 2026-12-01 building") == 1 and merged.count("- 2026-12-02 reworded") == 1
    assert merged.index("- 2026-10-01 created") < merged.index("- 2026-12-01 building") < merged.index("- 2026-12-02 reworded")
    assert not [ln for ln in merged if ln.startswith(("<<<<<<<", ">>>>>>>"))]


def test_land_specfiles_raises_differs_with_the_criteria_both_sides_changed():  # AC-266.8
    import land_specfiles
    base = SPEC.format(status="approved", questions="None.")
    ours = base.replace("then an email is sent.", "then two emails are sent.", 1)
    theirs = base.replace("then an email is sent.", "then a push is sent.", 1)
    with pytest.raises(land_specfiles.Differs) as exc:
        land_specfiles.merge_spec(base, ours, theirs)
    assert tuple(exc.value.criteria) == ("AC-007.1",)


# ---------------- AC-298.9 (replaces AC-266.9): the gate samples manifest is main's, refreshed after the reopened tasks ----------------

def gate_world(world, monkeypatch) -> None:
    """The gate script and a manifest on both sides, then a conflicting edit of the manifest on each."""
    monkeypatch.setenv("GATE_LOG", str(world.tmp / "gate.log"))
    monkeypatch.delenv("GATE_REFUSE", raising=False)
    seed(world, {SCRIPT: GATE_SCRIPT, MANIFEST: "samples: base\n"})


def conflict_in_manifest(world) -> None:
    on_branch(world, {MANIFEST: "samples: branch\n"}, "chore(gates): the branch's samples")
    on_main(world, {MANIFEST: "samples: main\n"}, "chore(gates): main's samples")


def gate_calls(world) -> list[str]:
    log = world.tmp / "gate.log"
    return log.read_text().splitlines() if log.is_file() else []


def test_a_manifest_only_conflict_takes_mains_version_reopens_no_task_and_restamps(world, capsys, monkeypatch):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert "SETTLED:" in out and "REOPENED" not in out
    clean_checkout(world)
    git(world.repo, "fetch", "-q", "origin")
    assert is_ancestor(world.repo, "origin/main", "HEAD")
    text = (world.repo / MANIFEST).read_text()
    assert "samples: main" in text.splitlines() and "samples: branch" not in text
    assert any(c.startswith("restamp") and "--reason" in c and "--since" in c for c in gate_calls(world)), gate_calls(world)
    assert "restamped: yes" in text                                          # restamped and committed
    assert committed_tasks(world.repo)["t1"]["done"] is True and committed_tasks(world.repo)["t2"]["done"] is True
    st = state(world)
    assert st["phase"] == "land" and "escalated" not in st


def capture_returns(world, monkeypatch, code: int, reason: str = "") -> None:
    """A refused restamp falls through to the capture: the preflight passes, `gate_refresh.capture` answers with `code`."""
    import gate_capture_gh
    import gate_refresh
    from support_298 import capture_settings, settings_file
    settings_file(world.tmp, monkeypatch, capture_settings())
    monkeypatch.setattr(gate_capture_gh, "preflight", lambda cfg: None)
    monkeypatch.setattr(gate_refresh, "capture",
                        lambda repo, cfg: gate_refresh.Outcome(code, ["captured 14 gate samples"] if code == 0 else [reason], reason))


def test_a_refused_restamp_is_captured_and_stops_only_when_the_capture_exits_3(world, capsys, monkeypatch):  # AC-298.9
    gate_world(world, monkeypatch)
    planned(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    monkeypatch.setenv("GATE_REFUSE", "1")
    capture_returns(world, monkeypatch, 3, "no self-hosted runner set for captures")
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 4, out + err
    stops = [ln for ln in out.splitlines() if ln.startswith("STOPPED: ")]
    assert len(stops) == 1 and "cannot capture here" in stops[0] and "manifest.yml" in stops[0], out
    st = state(world)
    assert st["cause"] == "decision" and "cannot capture here" in st["escalated"]
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)


def test_with_a_task_conflict_too_the_manifest_is_main_s_and_restamped_after_the_tasks(world, capsys, monkeypatch):  # AC-298.9
    gate_world(world, monkeypatch)
    conflict_in_f(world)
    conflict_in_manifest(world)
    go_back(world, capsys)
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err
    assert task_ids(out) == ["t1"]                                           # no task is reopened for the manifest
    assert f"TAKEN FROM MAIN {MANIFEST}" in out
    assert not [ln for ln in out.splitlines() if ln.startswith("REOPENED") and "manifest.yml" in ln]
    assert gate_calls(world) == []                                           # not restamped before the reopened task is built
    architect(world)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    assert "samples: main" in (world.repo / MANIFEST).read_text().splitlines()
    assert "restamped: yes" not in (world.repo / MANIFEST).read_text()
    assert not [c for c in gate_calls(world) if c.startswith("restamp")]
    feature_commit(world, {"f.txt": "one\nmain line\nfeature rebuilt on main\nthree\n"}, "merge(t1): rebuilt on main")
    assert spec.main(["--repo", str(world.repo), "task-done", "007", "t1"]) == 0
    git(world.repo, "add", "-A")
    git(world.repo, "commit", "-qm", "chore(plan): t1 done")
    rc, out, err = build(world, capsys, "resolved", "t1")
    assert rc == 0, out + err
    assert [c for c in gate_calls(world) if c.startswith("restamp")], gate_calls(world)    # restamped after the reopened task
    assert "restamped: yes" in (world.repo / MANIFEST).read_text()
    assert git(world.repo, "status", "--porcelain", "--untracked-files=no") == ""            # committed


# ---------------- AC-266.10: a path no task lists is assigned by the architect to exactly one task ----------------

def test_an_unassigned_path_is_given_to_the_architect_with_the_branchs_change(world, capsys):  # AC-266.10
    conflict_in_unowned(world)
    go_back(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-land")
    assert rc == 0, out + err                                                # no stop, no question for the person
    assert "UNASSIGNED extra.txt" in out and "STOPPED" not in out
    assert git(world.repo, "rev-parse", "HEAD") == head
    assert "escalated" not in state(world) and state(world)["phase"] == "build"
    rc, out, err = build(world, capsys, "state", "--json")
    assert rc == 0, err
    [entry] = json.loads(out)["unassigned"]
    assert entry["path"] == "extra.txt" and "+feature" in entry["diff"]      # the branch's change to the path
    rc, out, err = build(world, capsys, "state")
    assert rc == 0, err
    assert "unassigned: extra.txt" in out and "+feature" in out


def test_the_architect_adds_the_path_to_one_done_task_which_is_reopened(world, capsys):  # AC-266.10
    conflict_in_unowned(world)
    start_replan(world, capsys)
    t1_commits, t2_commits = commits_of(world.repo, "t1"), commits_of(world.repo, "t2")
    p = world.repo / PLAN_MD
    text = p.read_text()
    assert "files: [work.txt]" in text
    p.write_text(text.replace("files: [work.txt]", "files: [work.txt, extra.txt]", 1))    # t2 is done; the plan keeps it done
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 0, out + err
    committed = committed_tasks(world.repo)
    assert committed["t2"]["files"] == ["work.txt", "extra.txt"] and not committed["t2"].get("done")   # reopened by the commit
    assert committed["t1"]["done"] is True and commits_of(world.repo, "t1") == t1_commits
    assert commits_of(world.repo, "t2") == t2_commits
    assert (world.repo / "extra.txt").read_text() == "main\n"                # main's version; the task builds the change again
    assert "escalated" not in state(world)


@pytest.mark.parametrize("files_t1,files_t2", [
    ("files: [f.txt]", "files: [work.txt]"),
    ("files: [f.txt, extra.txt]", "files: [work.txt, extra.txt]"),
])
def test_a_re_plan_that_lists_the_path_in_no_task_or_two_tasks_is_refused(world, capsys, files_t1, files_t2):  # AC-266.10
    conflict_in_unowned(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    p = world.repo / PLAN_MD
    text = p.read_text().replace("files: [f.txt]", files_t1, 1).replace("files: [work.txt]", files_t2, 1)
    p.write_text(text)
    rc, out, err = build(world, capsys, "replan-commit")
    assert rc == 1, out + err
    assert "extra.txt" in out and "exactly one" in out
    assert git(world.repo, "rev-parse", "HEAD") == head


def test_a_blocker_for_the_path_stops_naming_it_and_changes_nothing(world, capsys):  # AC-266.10
    conflict_in_unowned(world)
    start_replan(world, capsys)
    head = git(world.repo, "rev-parse", "HEAD")
    rc, out, err = build(world, capsys, "replan-abort", "--reason", "BLOCKER: no owner")
    assert rc == 0, out + err
    assert any(ln.startswith("STOPPED: ") and "extra.txt" in ln for ln in out.splitlines()), out
    st = state(world)
    assert st["phase"] == "land" and st["cause"] == "decision" and "extra.txt" in st["escalated"]
    assert git(world.repo, "rev-parse", "HEAD") == head
    clean_checkout(world)
    assert tasks(world.repo)["t2"]["done"] is True

