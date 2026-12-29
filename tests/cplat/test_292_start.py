"""Spec 292 acceptance tests: starting a one-session build (AC-292.1, AC-292.3, AC-292.9 end, AC-292.10 continue).

Seams: a real git repo under tmp_path (support_292); the commands through `cplat.main(["component", "build", "one-session", ...])`
and `cplat component ship start`; `claude`, `devbox` and `gh` are never called.
"""
import json
import re
from pathlib import Path

import pytest

import cplat
import headless
import ship
from support_292 import SID, MARKER, World, build_commit, commit, git, make_repo, mark, snapshot, verification
from test_headless import fake_claude
from test_headless import runs as headless_runs

ROOT = Path(__file__).resolve().parents[2]
COMMANDS = ROOT / "plugins" / "component" / "commands"


def start(repo, capsys, *argv):
    capsys.readouterr()
    rc = cplat.main(["component", "build", "one-session", "start", SID, *argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def ship_start(repo, capsys, *argv):
    capsys.readouterr()
    rc = cplat.main(["component", "ship", "--repo", str(repo), "start", SID, *argv])
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def copier(repo, shape):
    (repo / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{shape}\nproject_name: work\n")
    commit(repo, "chore: copier answers")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


# ---------------- AC-292.1: one session, no plan, no locked tests, no role agents ----------------

def test_start_begins_the_build_on_the_feature_branch_without_a_plan_or_locked_tests_ac_292_1(tmp_path, monkeypatch, capsys):  # AC-292.1
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    rc, out, err = start(repo, capsys)
    assert rc == 0, out + err
    assert out.splitlines()[0] == f"one-session build: {SID} on feature/{SID} (rounds 0 of 3)"
    assert git(repo, "rev-parse", "--abbrev-ref", "HEAD") == f"feature/{SID}"
    assert not (repo / "docs" / "specs" / SID / "plan.md").exists()
    assert "status: building" in (repo / "docs" / "specs" / SID / "spec.md").read_text()
    subjects = git(repo, "log", "--format=%s", "main..HEAD").splitlines()
    assert subjects == [f"docs(spec): start building {SID}"]            # no commit of acceptance tests
    body = git(repo, "log", "-1", "--format=%B")
    assert MARKER in body and "Signed-off-by:" in body


def test_the_brief_holds_every_criterion_the_non_goals_and_the_rules_ac_292_1(tmp_path, monkeypatch, capsys):  # AC-292.1
    repo = make_repo(tmp_path, monkeypatch, n=3)
    World(tmp_path, monkeypatch, repo)
    rc, out, err = start(repo, capsys)
    assert rc == 0, out + err
    for i in (1, 2, 3):
        assert f"AC-007.{i}" in out and f"when it crosses, then thing {i} happens" in out
    assert "SMS" in out                                                  # the non-goals
    low = out.lower()
    assert "subagent" in low and "git commit -s" in out and "--no-verify" in out
    assert "one-session submit" in out and "--not-done" in out
    assert out.rstrip().splitlines()[-1].startswith("next: ")


def test_a_start_for_ship_names_the_ship_pr_command_ac_292_1(tmp_path, monkeypatch, capsys):  # AC-292.1
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    rc, out, err = start(repo, capsys, "--ship")
    assert rc == 0, out + err
    assert "cplat component ship pr" in out  # interface: the command line that `start --ship` prints (design.md brief)


@pytest.mark.parametrize("name", ["build.md", "ship.md"])
def test_both_commands_take_the_option_and_hand_over_to_one_session_start_ac_292_1(name):  # AC-292.1
    text = (COMMANDS / name).read_text()
    assert "--one-session" in text
    assert "cplat component build one-session start" in text  # interface: the command line both commands run to hand over


def test_a_headless_one_session_prompt_gets_no_agent_tool_ac_292_1(monkeypatch):  # AC-292.1
    monkeypatch.delenv("CPLAT_HEADLESS_LEAN", raising=False)
    args = headless.session_tools(f"/component:ship {SID} --one-session")
    tools = args[args.index("--tools") + 1].split(",")
    assert "Agent" not in tools and "SendMessage" not in tools
    assert {"Bash", "Read", "Edit", "Write"} <= set(tools)


# ---------------- AC-292.3: refusals start nothing and change nothing ----------------

REFUSALS = [
    ("shape", {"shape": "service-go"}, "shape service-go has no fault check"),
    ("parent", {"extra": "parent: 100-big-system\n"}, f"{SID} is a part of system spec 100-big-system"),
    ("many", {"n": 13}, f"{SID} has 13 active criteria (at most 12)"),
    ("plan", {"plan": True}, "today's path has started: plan.md exists"),
    ("draft", {"status": "draft"}, f"{SID} is draft"),
]


@pytest.mark.parametrize("kw,reason", [(k, r) for _, k, r in REFUSALS], ids=[n for n, _, _ in REFUSALS])
@pytest.mark.parametrize("ship_flag", [False, True], ids=["build", "ship"])
def test_a_refused_start_prints_the_reason_and_changes_nothing_ac_292_3(tmp_path, monkeypatch, capsys, kw, reason, ship_flag):  # AC-292.3
    repo = make_repo(tmp_path, monkeypatch, **kw)
    w = World(tmp_path, monkeypatch, repo)
    before = snapshot(repo)
    rc, out, err = start(repo, capsys, *(["--ship"] if ship_flag else []))
    assert rc == 1, out + err
    text = out + err
    assert f"one-session build refused: {reason}" in text
    assert re.search(rf"today's path: /component:{'ship' if ship_flag else 'build'} 0*7\b", text)
    assert snapshot(repo) == before
    assert not list(Path(git(repo, "rev-parse", "--absolute-git-dir")).glob("cplat-one-session*"))
    assert w.reviews() == [] and w.devbox_runs() == []


def test_exactly_twelve_active_criteria_are_accepted_ac_292_3(tmp_path, monkeypatch, capsys):  # AC-292.3
    repo = make_repo(tmp_path, monkeypatch, n=12)
    World(tmp_path, monkeypatch, repo)
    rc, out, err = start(repo, capsys)
    assert rc == 0, out + err
    assert "one-session build refused" not in out + err
    assert out.splitlines()[0] == f"one-session build: {SID} on feature/{SID} (rounds 0 of 3)"


def test_acceptance_tests_already_committed_refuse_the_start_ac_292_3(tmp_path, monkeypatch, capsys):  # AC-292.3
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    git(repo, "checkout", "-q", "-b", f"feature/{SID}")
    sha = commit(repo, f"test(007): acceptance tests for {SID}", {"tests/test_alerts.py": "def test_x():  # AC-007.1\n    assert False\n"})
    before = snapshot(repo)
    rc, out, err = start(repo, capsys)
    assert rc == 1
    assert f"one-session build refused: today's path has started: acceptance tests committed in {sha[:7]}" in out + err
    assert snapshot(repo) == before


def test_a_ship_start_with_the_option_refuses_a_shape_without_a_fault_check_ac_292_3(tmp_path, monkeypatch, capsys):  # AC-292.3
    repo = make_repo(tmp_path, monkeypatch, shape="service-go")
    copier(repo, "service-go")
    before = snapshot(repo)
    rc, out, err = ship_start(repo, capsys, "--one-session")
    assert rc == 1, out + err
    assert "one-session build refused: shape service-go has no fault check" in out + err
    assert "/component:ship" in out + err
    assert snapshot(repo) == before
    assert ship.load_state(repo) is None


def test_a_ship_start_with_the_option_refuses_a_started_plan_ac_292_3(tmp_path, monkeypatch, capsys):  # AC-292.3
    repo = make_repo(tmp_path, monkeypatch, shape="service-python", plan=True)
    copier(repo, "service-python")
    before = snapshot(repo)
    rc, out, err = ship_start(repo, capsys, "--one-session")
    assert rc == 1, out + err
    assert "one-session build refused: today's path has started: plan.md exists" in out + err
    assert snapshot(repo) == before and ship.load_state(repo) is None


# ---------------- AC-292.9: a session that ends with criteria missing stops the build ----------------

def world_with_one_criterion_done(tmp_path, monkeypatch):
    repo = make_repo(tmp_path, monkeypatch)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo, tests_for=[1])                                   # AC-007.2 has no test
    return repo, w


@pytest.mark.parametrize("reason", ["session-ended", "budget"])
def test_a_session_end_with_an_untested_criterion_stops_the_build_ac_292_9(tmp_path, monkeypatch, capsys, reason):  # AC-292.9
    repo, w = world_with_one_criterion_done(tmp_path, monkeypatch)
    rc, out, err = w.run(capsys, "end", SID, "--reason", reason)
    assert rc == 4, out + err
    assert "not finished in one session: 1 of 2 criteria done, missing: AC-007.2" in out + err
    assert "split the spec" in out + err and re.search(r"/component:plan 0*7\b", out + err)
    assert w.reviews() == [] and verification(repo) == ""
    assert "status: building" in (repo / "docs" / "specs" / SID / "spec.md").read_text()
    assert git(repo, "status", "--porcelain") == ""


def one_session_ship_run(tmp_path, monkeypatch, capsys):
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    copier(repo, "service-python")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(
        '{"permissions": {"allow": ["Bash(devbox run *)", "Bash(cplat *)", "Read(~/.claude/plugins/**)"]}}')
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "A")
    rc, out, err = ship_start(repo, capsys, "--one-session")
    assert rc == 0, out + err
    return repo


def test_headless_ends_an_unfinished_one_session_run_and_starts_no_further_session_ac_292_9(tmp_path, monkeypatch, capsys):  # AC-292.9
    repo = one_session_ship_run(tmp_path, monkeypatch, capsys)
    monkeypatch.setattr(headless, "notify", lambda *a: None)
    fake_claude(tmp_path, monkeypatch, "exit 0")                                          # a session that ends with nothing done
    capsys.readouterr()
    headless.main([f"/component:ship {SID} --one-session", "--repo", str(repo)])
    cap = capsys.readouterr()
    assert headless_runs(repo) == 1                                                       # no second session
    assert "not finished in one session" in cap.out + cap.err
    assert "status: building" in (repo / "docs" / "specs" / SID / "spec.md").read_text()


def test_the_stop_hook_hands_a_one_session_run_to_submit_and_ends_it_with_the_stop_line_ac_292_9(tmp_path, monkeypatch, capsys):  # AC-292.9
    repo = one_session_ship_run(tmp_path, monkeypatch, capsys)
    hook = {"session_id": "A", "cwd": str(repo)}
    first = ship.gate(repo, hook, run_tests=False)
    assert first["decision"] == "block"
    assert "cplat component build one-session submit" in first["reason"] and "--not-done" in first["reason"]
    for _ in range(6):                                                                    # stops without progress end the run
        ship.gate(repo, hook, run_tests=False)
    assert "not finished in one session" in json.dumps(ship.load_state(repo))


def test_submit_with_not_done_stops_before_any_check_or_review_ac_292_9(tmp_path, monkeypatch, capsys):  # AC-292.9
    repo = make_repo(tmp_path, monkeypatch, n=3)
    w = World(tmp_path, monkeypatch, repo)
    mark(repo)
    build_commit(repo)
    rc, out, err = w.run(capsys, "submit", SID, "--not-done", "AC-007.3")
    assert rc == 4, out + err
    assert "not finished in one session: 2 of 3 criteria done, missing: AC-007.3" in out + err
    assert w.reviews() == [] and w.devbox_runs() == []
    assert "status: building" in (repo / "docs" / "specs" / SID / "spec.md").read_text()


def test_unfinished_line_names_the_counts_and_the_ids_ac_292_9(tmp_path, monkeypatch):  # AC-292.9
    import onesession_state
    repo = make_repo(tmp_path, monkeypatch, n=3)
    mark(repo)
    build_commit(repo, tests_for=[1])
    line = onesession_state.unfinished_line(repo, SID, ["AC-007.3"])
    assert line == "not finished in one session: 1 of 3 criteria done, missing: AC-007.2, AC-007.3"


# ---------------- AC-292.10: the same command again continues ----------------

def test_a_second_start_continues_on_the_same_path_ac_292_10(tmp_path, monkeypatch, capsys):  # AC-292.10
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    assert start(repo, capsys)[0] == 0
    head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")                                  # an interrupted session, a fresh one
    rc, out, err = start(repo, capsys)
    assert rc == 0, out + err
    assert out.splitlines()[0] == "continues: one-session build"
    assert "rounds 0 of 3 used" in out and head[:7] in out
    assert git(repo, "rev-parse", f"feature/{SID}") == head              # no new commit, no new branch


def test_the_rounds_used_are_kept_when_the_build_continues_ac_292_10(tmp_path, monkeypatch, capsys):  # AC-292.10
    repo = make_repo(tmp_path, monkeypatch)
    World(tmp_path, monkeypatch, repo)
    mark(repo, rounds=2)
    git(repo, "checkout", "-q", "main")
    rc, out, err = start(repo, capsys)
    assert rc == 0, out + err
    assert out.splitlines()[0] == "continues: one-session build" and "rounds 2 of 3 used" in out


def test_a_ship_start_without_the_option_continues_a_one_session_run_ac_292_10(tmp_path, monkeypatch, capsys):  # AC-292.10
    repo = make_repo(tmp_path, monkeypatch, shape="service-python")
    copier(repo, "service-python")
    rc, out, err = ship_start(repo, capsys, "--one-session")
    assert rc == 0, out + err
    assert "continues: one-session build" not in out                    # the first start is not a continuation
    st = ship.load_state(repo)
    assert st["build_path"] == "one-session" and st["merge"] is False and st["phase"] == "build"
    rc, out, err = ship_start(repo, capsys)                              # the same command again, without the option
    assert rc == 0, out + err
    assert "continues: one-session build" in out
    assert ship.load_state(repo)["build_path"] == "one-session"
