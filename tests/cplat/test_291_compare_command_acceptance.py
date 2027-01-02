"""Spec 291: acceptance tests of the command `cplat platform runs compare`. The seams are those of the design: `compare_session.run`
and `compare_grade.run` (every git, gh and test call), `CPLAT_CLAUDE` (a fake claude executable), `runs.open_store` (an in-memory
store), `compare_records.now` and `runs_compare.interactive`. No real session starts, nothing touches the network or a real clone.

Two things the design leaves open are fixed here and must be read as the contract of these tests: the fake `run` answers a tree
query with the tree id of tasks.json and a root-commit query with one fixed id, and `compare_loaded.read/breaks/forbidden_reads` are
replaced where a test needs a session with a given loaded list (the loaded list itself is tested in the modules file)."""
import datetime as dt
import json
import os
import re
import stat
import sys
from pathlib import Path

import pytest

import core
import runs
import waiting
from test_runs import clock, mem, store, stored  # noqa: F401  (fixtures)
from test_runs import followups as stored_followups
from usage_support import projects  # noqa: F401  (fixture)

MODEL = "claude-opus-5-5"
TASKS = ("build", "due-dates", "existing-change")
SETUPS = ("plain", "light", "full")
ROTATION = {1: ("plain", "light", "full"), 2: ("light", "full", "plain"), 3: ("full", "plain", "light")}
SELECTION_NOTE = "tasks selected: plain failed each at least once in three trial runs, so these pass rates do not describe everyday work"
COMPARE = core.PLATFORM_ROOT / "scripts" / "cplat" / "benchmark" / "compare"
SETTINGS = {"permissions": {"allow": ["Bash(devbox run *)", "Bash(git *)"]}}
CLAUDE_MD = "# Todo service\n\nRules.\n\n## Claude Code agents\n\nUse /component:plan and component:coder.\n\n## Checks\n\nRun devbox run test.\n"

FAKE_CLAUDE = '''#!{py}
import json, os, sys
out = os.environ["FAKE_OUT"]
args = sys.argv[1:]
plugin = args[args.index("--plugin-dir") + 1] if "--plugin-dir" in args else None
files = []
if plugin and os.path.isdir(plugin):
    for root, _, names in os.walk(plugin):
        files += [os.path.relpath(os.path.join(root, n), plugin) for n in names]
claude_md = open("CLAUDE.md").read() if os.path.exists("CLAUDE.md") else None
n = len([f for f in os.listdir(out) if f.startswith("call-")])
json.dump({{"args": args, "env": dict(os.environ), "cwd": os.getcwd(), "ls": sorted(os.listdir(".")), "claude_md": claude_md,
           "plugin_files": sorted(files)}}, open(os.path.join(out, "call-%d.json" % n), "w"))
print(json.dumps({{"type": "system", "subtype": "init", "model": os.environ.get("FAKE_MODEL", "")}}))
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "result": "done"}}))
'''


def tasks_json():
    return json.loads((COMPARE / "tasks.json").read_text())


# ---- the world: fake git, gh, test runs and claude --------------------------------------------------------------------------------

class World:
    def __init__(self, tmp_path, monkeypatch):
        self.log: list[list[str]] = []
        self.private = True
        self.description = "A small todo service"
        self.dirty = ""
        self.prs: list[dict] = []
        self.total, self.failing = 4, []
        self.test_rc = 0
        self.tree = tasks_json()["candidates"][0]["sample"]["tree"]
        self.out = tmp_path / "fake-out"
        self.out.mkdir()
        exe = tmp_path / "claude"
        exe.write_text(waiting.with_prelude(FAKE_CLAUDE.format(py=sys.executable)))
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        monkeypatch.setenv("CPLAT_CLAUDE", str(exe))
        monkeypatch.setenv("FAKE_OUT", str(self.out))
        monkeypatch.setenv("FAKE_MODEL", MODEL)
        self.reference = (True, "ok")
        self.loaded = {"plugins": [], "agents": [], "commands": [], "hooks": [], "mcp_servers": [], "instruction_files": ["/clone/CLAUDE.md"],
                       "model_ids": {"main": MODEL, "subagents": {}}}
        self.breaks = None
        self.forbidden = None

    def run(self, cmd, cwd=None, timeout=None):
        cmd = [str(c) for c in cmd]
        self.log.append(cmd)
        line = " ".join(cmd)
        if cmd[0] == "gh":
            if "repo" in cmd and "view" in cmd:
                return 0, json.dumps({"visibility": "PRIVATE" if self.private else "PUBLIC", "isPrivate": self.private,
                                      "description": self.description}), ""
            if "pr" in cmd and "list" in cmd or "pulls" in line:
                return 0, json.dumps(self.prs), ""
            if "api" in cmd and "tree" in line:
                return 0, self.tree + "\n", ""
            return 0, "[]", ""
        if cmd[0] == "git":
            if "status" in cmd and "--porcelain" in cmd:
                return 0, self.dirty if "plugins" in line else "", ""
            if "clone" in cmd:
                dest = Path(cmd[-1])
                dest.mkdir(parents=True, exist_ok=True)
                (dest / "CLAUDE.md").write_text(CLAUDE_MD)
                (dest / ".claude").mkdir(exist_ok=True)
                (dest / ".claude" / "settings.json").write_text(json.dumps(SETTINGS))
                (dest / "app.py").write_text("print('todo')\n")
                return 0, "", ""
            if "rev-list" in cmd:
                return 0, "r" * 40 + "\n", ""
            if "show" in cmd and any(a.endswith("settings.json") for a in cmd):
                return 0, json.dumps(SETTINGS), ""
            if "tree" in line:
                return 0, self.tree + "\n", ""
            return 0, "", ""
        junit = next((a.split("=", 1)[1] for a in cmd if a.startswith("--junitxml=")), None)
        if junit is not None:
            if self.test_rc:
                return self.test_rc, "", "cannot start"
            cases = "".join(f'<testcase classname="t" name="{n}"><failure message="boom">AssertionError: {n}</failure></testcase>'
                            for n in self.failing)
            cases += "".join(f'<testcase classname="t" name="ok{i}"/>' for i in range(self.total - len(self.failing)))
            Path(junit).write_text(f'<testsuites><testsuite tests="{self.total}">{cases}</testsuite></testsuites>')
            return (1 if self.failing else 0), "", ""
        return 0, "", ""

    def calls(self):
        return [json.loads(p.read_text()) for p in sorted(self.out.glob("call-*.json"), key=lambda p: int(p.stem.split("-")[1]))]

    def assert_nothing_started(self):
        assert self.calls() == []
        assert not [c for c in self.log if "clone" in c or "push" in c or "reset" in c]


@pytest.fixture()
def world(tmp_path, store, clock, projects, monkeypatch):  # noqa: F811
    import compare_grade
    import compare_loaded
    import compare_session
    import compare_tasks
    import runs_compare
    w = World(tmp_path, monkeypatch)
    monkeypatch.setattr(compare_session, "run", w.run)
    monkeypatch.setattr(compare_grade, "run", w.run)
    monkeypatch.setattr(compare_grade, "check_reference", lambda *a, **k: w.reference)
    monkeypatch.setattr(compare_session, "start_rev",
                        lambda task, setup="plain": __import__("hashlib").sha1(f"rev-{task.name}".encode()).hexdigest())
    monkeypatch.setattr(compare_loaded, "read", lambda *a, **k: w.loaded)
    monkeypatch.setattr(compare_loaded, "breaks", lambda *a, **k: w.breaks)
    monkeypatch.setattr(compare_loaded, "forbidden_reads", lambda *a, **k: w.forbidden)
    monkeypatch.setattr(runs_compare, "interactive", lambda: False)
    w.compare_tasks = compare_tasks
    return w


def cli(capsys, *argv):
    import runs_compare
    rc = runs_compare.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out + cap.err


# ---- seeding the store through the run record the command itself writes -------------------------------------------------------------

def state(name):
    import compare_session
    import compare_tasks
    task = compare_tasks.load(name)[0]
    return compare_session.start_rev(task, "plain"), compare_tasks.statement_sha(task), compare_tasks.hidden_tests_sha(task)


def seed(clock, comparison, task, setup, *, trial=False, idx=1, passed=4, total=4, failing=(), valid=True, invalid=None, pr=True,
         cost=1.0, tokens=1000, minutes=10.0, model=MODEL, stale=None, main_model=None, subagents=None, person="no", reason=None,
         outcome=None):
    rev, ssha, hsha = state(task)
    sample = {"repo": "ika100-demo/todo-service", "start_rev": rev, "files_of": None, "adoption_rev": None}
    shas = {"statement_sha": ssha, "hidden_tests_sha": hsha}
    if stale:
        if stale == "sample revision":
            sample["start_rev"] = "f" * 40
        else:
            shas["statement_sha" if stale == "statement" else "hidden_tests_sha"] = "000000000000"
    grade = ({"passed": passed, "total": total, "failing": list(failing),
              "failures": [{"name": n, "output": f"AssertionError in {n}: expected 422"} for n in failing],
              "commit": "c" * 40, "error": None} if pr else None)
    ok = valid and pr and total > 0 and passed == total
    bench = {"comparison": comparison, "trial": trial, "task": task, "setup": setup, "round": idx, "model": model, "sample": sample, **shas,
             "permissions_sha": "abcdef012345", "limits": {"minutes": 240, "cost_usd": 15},
             "platform": {"commit": "abc1234def5678", "plugins_tree": "d" * 40}, "prices_taken": "2026-11-21",
             "loaded": {"plugins": [], "agents": [], "commands": [], "hooks": [], "mcp_servers": [], "instruction_files": ["/clone/CLAUDE.md"],
                        "model_ids": {"main": main_model or model, "subagents": subagents or {}}},
             "valid": valid, "invalid": None if valid else (invalid or "usage limit"),
             "pr": {"number": 7, "head": "b" * 40} if pr else None, "grade": grade,
             "person_needed": person, "person_reason": reason, "minutes": minutes, "cost_usd": cost, "tokens": tokens}
    clock.now += dt.timedelta(minutes=1)
    rid = runs.start("comparison", repo="ika100-demo/todo-service", mode="headless")
    runs.finish(rid, outcome or ("done" if ok else "failed"), fields={"benchmark": bench})
    return rid


def seed_trials(clock, comparison, task, *, failing=True, confirm="yes", n=3, cost=1.0):
    rids = []
    for i in range(1, n + 1):
        bad = failing and i == 1
        rids.append(seed(clock, comparison, task, "plain", trial=True, idx=i, passed=3 if bad else 4, failing=["test_due_on_invalid"] if bad else (),
                         cost=cost))
    if confirm:
        rev, ssha, hsha = state(task)
        runs.followup(comparison, "comparison-confirm", {"task": task, "answer": confirm, "model": MODEL, "sample_rev": rev, "statement_sha": ssha,
                                                          "hidden_tests_sha": hsha, "failed_tests": ["test_due_on_invalid"], "trial_runs": rids})
    return rids


def qualify_all(clock, comparison="c1", cost=1.0):
    for t in TASKS:
        seed_trials(clock, comparison, t, cost=cost)


def seed_comparison(clock, comparison="c1", passes=None, *, skip=(), costs=None):
    """Like below; a value of `costs` may also be a list of three costs (one per round)."""
    """27 valid runs; passes[(task, setup)] = list of three bools (default: all pass); skip = (task, setup, round) not written."""
    rnd = {}
    for task in TASKS:
        for setup in SETUPS:
            for i in range(3):
                if (task, setup, i + 1) in skip:
                    continue
                ok = (passes or {}).get((task, setup), [True, True, True])[i]
                cost = (costs or {}).get((task, setup), 1.0)
                cost = cost[i] if isinstance(cost, list) else cost
                rnd[(task, setup, i + 1)] = seed(clock, comparison, task, setup, idx=i + 1, passed=4 if ok else 3, failing=() if ok else ("test_x",), cost=cost)
    return rnd


def comparison_records(store):
    return [r for r in stored(store) if r.get("kind") == "comparison"]


# ---- AC-291.2: refusals before any session -------------------------------------------------------------------------------------------

def test_max_cost_above_the_limit_is_refused(world, capsys):  # AC-291.2
    rc, out = cli(capsys, "--model", MODEL, "--max-cost", "121")
    assert rc == 1 and "refused: --max-cost 121 is above the limit of USD 120" in out
    world.assert_nothing_started()


def test_a_trial_refuses_a_higher_max_cost_too(world, capsys):  # AC-291.2
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL, "--max-cost", "500")
    assert rc == 1 and "is above the limit of USD 120" in out
    world.assert_nothing_started()


def test_a_model_without_its_own_price_entry_is_refused_and_no_older_price_is_used(world, capsys):  # AC-291.2
    rc, out = cli(capsys, "--model", "claude-opus-5-6")
    assert rc == 1 and "refused: no price for claude-opus-5-6 in prices.json" in out
    world.assert_nothing_started()


def test_uncommitted_changes_in_plugins_are_refused(world, capsys):  # AC-291.2
    world.dirty = " M plugins/component/agents/coder.md\n"
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and "refused: plugins/ has uncommitted changes" in out
    world.assert_nothing_started()


def test_an_unconfigured_run_store_is_refused(world, capsys, monkeypatch):  # AC-291.2
    monkeypatch.delenv("CPLAT_RUNS_REPO")
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and "refused: no run store configured (CPLAT_RUNS_REPO is not set)" in out
    world.assert_nothing_started()


def test_a_public_run_store_is_refused(world, capsys, mem):  # AC-291.2
    mem.vis = "public"
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and f"refused: run store {mem.slug} is not private" in out
    world.assert_nothing_started()


def test_a_sample_repo_that_is_not_private_is_refused(world, capsys):  # AC-291.2
    world.private = False
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and re.search(r"refused: sample repo \S+/\S+ of due-dates is not private", out)
    world.assert_nothing_started()


def test_a_copy_whose_root_commit_has_other_files_is_refused(world, capsys):  # AC-291.2
    world.tree = "0" * 40
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and re.search(r"refused: sample repo \S+: its root commit does not hold the files of 136a96f", out)
    world.assert_nothing_started()


def test_a_failing_reference_check_stops_a_trial_and_a_comparison(world, capsys, clock):  # AC-291.2
    world.reference = (False, "due-dates: reference 0 of 9 passed; unmodified sample 0 of 9 passed: reference fails")
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and re.search(r"refused: reference check of \S+ failed: ", out)
    world.assert_nothing_started()
    qualify_all(clock)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and "refused: reference check of " in out
    world.assert_nothing_started()


def test_check_reference_prints_a_line_per_candidate_and_starts_no_session(world, capsys):  # AC-291.2
    rc, out = cli(capsys, "--check-reference")
    assert rc == 0 and all(t in out for t in TASKS)
    world.reference = (False, "build: reference 0 of 5 passed; unmodified sample 0 of 5 passed: reference fails")
    rc, out = cli(capsys, "--check-reference")
    assert rc == 1 and "reference fails" in out
    world.assert_nothing_started()


def spent_world(clock):
    """Nine trial runs of USD 10 (90), an invalid comparison run of USD 20 and an outdated one of USD 10: USD 120.00 in all."""
    qualify_all(clock, cost=10.0)
    seed(clock, "c1", "build", "plain", idx=1, valid=False, invalid="usage limit", cost=20.0)
    seed(clock, "c1", "build", "light", idx=1, stale="statement", cost=10.0)


def test_a_comparison_starts_no_run_once_the_spending_limit_is_reached(world, capsys, clock):  # AC-291.2
    spent_world(clock)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and "spending limit reached: USD 120.00 of 120.00; 0 of 27 runs done" in out
    assert world.calls() == []
    rc, out = cli(capsys, "--model", MODEL, "--max-cost", "50")
    assert rc == 1 and "spending limit reached: USD 120.00 of 50.00; 0 of 27 runs done" in out
    assert world.calls() == []


def test_a_trial_starts_no_run_once_the_spending_limit_is_reached(world, capsys, clock):  # AC-291.2
    seed(clock, "c1", "build", "plain", trial=True, idx=1, valid=False, invalid="network", cost=120.0)
    rc, out = cli(capsys, "--trial", "build", "--model", MODEL)
    assert rc == 1 and "spending limit reached: USD 120.00 of 120.00; 0 of 3 trial runs of build done; 0 of 3 tasks qualified" in out
    assert world.calls() == []


# ---- AC-291.1: the order of the 27 runs, the dry run, the resume ----------------------------------------------------------------------

RUN_LINE = re.compile(r"^run (\d+) of 27: (\S+) (\w+) \(round (\d)\)$", re.M)


def test_the_dry_run_prints_the_27_runs_in_rounds_and_starts_nothing(world, capsys, clock):  # AC-291.1
    qualify_all(clock)
    rc, out = cli(capsys, "--model", MODEL, "--dry-run")
    assert rc == 0
    got = [(int(i), t, s, int(r)) for i, t, s, r in RUN_LINE.findall(out)]
    assert got == [(i, t, s, r) for i, (r, t, s) in enumerate(((r, t, s) for r in (1, 2, 3) for t in TASKS for s in ROTATION[r]), start=1)]
    assert re.search(r"^comparison c1 of claude-opus-5-5, limit USD 120, spent USD ", out, re.M)
    world.assert_nothing_started()


def test_the_dry_run_prints_the_full_prompt_of_every_cell(world, capsys, clock):  # AC-291.1
    import compare_tasks
    qualify_all(clock)
    rc, out = cli(capsys, "--model", MODEL, "--dry-run")
    assert rc == 0
    for name in TASKS:
        task = compare_tasks.load(name)[0]
        common = compare_tasks.common(task)
        for setup in SETUPS:
            block = out.split(f"== {name} {setup} ==")[1].split("== ")[0]
            assert "prompt:" in block and common in block
            assert ("/component:plan " in block and "/component:build " in block) == (setup == "full")


def test_the_same_command_continues_with_the_runs_that_have_no_valid_record(world, capsys, clock):  # AC-291.1
    qualify_all(clock)
    seed_comparison(clock, skip={("build", "plain", 3), ("due-dates", "light", 2), ("existing-change", "full", 1)})
    seed(clock, "c1", "build", "plain", idx=3, valid=False, invalid="network")                 # an invalid run does not count
    seed(clock, "c1", "existing-change", "full", idx=1, stale="hidden tests")                  # nor an outdated one
    rc, out = cli(capsys, "--model", MODEL, "--dry-run")
    assert rc == 0
    assert sorted((t, s) for _, t, s, _ in RUN_LINE.findall(out)) == [("build", "plain"), ("due-dates", "light"), ("existing-change", "full")]


# ---- AC-291.11, AC-291.12: trials and qualification ----------------------------------------------------------------------------------

def test_a_trial_dry_run_lists_three_plain_runs(world, capsys):  # AC-291.11
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL, "--dry-run")
    assert rc == 0
    assert re.findall(r"^trial run (\d) of 3: due-dates plain", out, re.M) == ["1", "2", "3"]
    world.assert_nothing_started()


def test_an_unknown_task_is_refused_naming_the_candidates(world, capsys):  # AC-291.11
    rc, out = cli(capsys, "--trial", "no-such-task", "--model", MODEL)
    assert rc == 1 and "unknown task no-such-task; candidates: " in out and "due-dates" in out
    world.assert_nothing_started()


REASONS = [
    ("two runs", dict(n=2), "2 of 3 valid trial runs"),
    ("all passed", dict(failing=False), "plain passed all 3"),
    ("not confirmed", dict(confirm=None), "failed tests not confirmed"),
    ("answered no", dict(confirm="no"), "failed tests not covered by the statement"),
]


@pytest.mark.parametrize("label,kw,reason", REASONS, ids=[r[0] for r in REASONS])
def test_a_task_that_does_not_qualify_gives_its_reason(world, capsys, clock, label, kw, reason):  # AC-291.12
    seed_trials(clock, "c1", "build", **kw)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and "refused: exactly three qualified tasks are needed, 0 are" in out
    assert f"build: not qualified: {reason}" in out
    assert "due-dates: not qualified: 0 of 3 valid trial runs" in out and "existing-change: not qualified: 0 of 3 valid trial runs" in out
    world.assert_nothing_started()


def test_a_trial_run_without_a_pr_qualifies_nothing(world, capsys, clock):  # AC-291.12
    seed(clock, "c1", "build", "plain", trial=True, idx=1, pr=False, person="yes", reason="no PR")
    seed(clock, "c1", "build", "plain", trial=True, idx=2)
    seed(clock, "c1", "build", "plain", trial=True, idx=3)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and "build: not qualified: no PR failed a hidden test" in out


@pytest.mark.parametrize("what", ["sample revision", "statement", "hidden tests"])
def test_a_change_since_the_trial_outdates_it(world, capsys, clock, what):  # AC-291.12
    for i in (1, 2, 3):
        seed(clock, "c1", "build", "plain", trial=True, idx=i, passed=3 if i == 1 else 4, failing=["test_x"] if i == 1 else (), stale=what)
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 1 and f"build: not qualified: {what} changed since the trial" in out


def test_confirm_needs_an_interactive_terminal(world, capsys, clock, store):  # AC-291.12
    seed_trials(clock, "c1", "due-dates", confirm=None)
    rc, out = cli(capsys, "--confirm", "due-dates")
    assert rc == 1 and "--confirm needs an interactive terminal" in out
    assert not [f for f in stored_followups(store) if f["followup"] == "comparison-confirm"]


@pytest.mark.parametrize("answers,line,stored_answer", [
    (["yes"], "due-dates: confirmed", "yes"),
    (["maybe", "no"], "due-dates: failed tests not covered by the statement", "no"),
])
def test_confirm_shows_the_statement_and_the_failed_tests_and_stores_the_answer(world, capsys, clock, store, monkeypatch, answers, line, stored_answer):  # AC-291.12
    import runs_compare
    seed_trials(clock, "c1", "due-dates", confirm=None)
    monkeypatch.setattr(runs_compare, "interactive", lambda: True)
    prompts = []

    def fake_input(prompt=""):
        prompts.append(prompt)
        return answers[len(prompts) - 1]
    monkeypatch.setattr("builtins.input", fake_input)
    rc, out = cli(capsys, "--confirm", "due-dates")
    assert rc == 0 and line in out
    assert "## Acceptance criteria" in out and "test_due_on_invalid" in out and "AssertionError in test_due_on_invalid" in out
    assert prompts == ["Does every failed test check something the statement says? [yes/no] "] * len(answers)
    got = [f for f in stored_followups(store) if f["followup"] == "comparison-confirm"]
    assert len(got) == 1 and got[0]["task"] == "due-dates" and got[0]["answer"] == stored_answer and got[0]["run_id"] == "c1"


def test_confirm_of_a_task_without_a_failed_pr_is_refused(world, capsys, clock, monkeypatch):  # AC-291.12
    import runs_compare
    seed_trials(clock, "c1", "due-dates", failing=False, confirm=None)
    monkeypatch.setattr(runs_compare, "interactive", lambda: True)
    rc, out = cli(capsys, "--confirm", "due-dates")
    assert rc == 1 and "due-dates: not qualified: plain passed all 3" in out


# ---- AC-291.13: neutral names --------------------------------------------------------------------------------------------------------

def test_a_folder_with_a_refused_word_stops_the_command_before_the_first_session(world, capsys, monkeypatch, tmp_path):  # AC-291.13
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "bench-state"))
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1
    assert re.search(r'not neutral: (clone path|folder path) "[^"]*bench-state[^"]*" of due-dates contains "bench"', out)
    assert world.calls() == []


def test_the_dry_run_prints_the_names_and_exits_1_on_a_hit(world, capsys, monkeypatch, tmp_path):  # AC-291.13
    monkeypatch.setenv("CPLAT_RUNS_DIR", str(tmp_path / "run_full2"))
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL, "--dry-run")
    assert rc == 1 and "names:" in out and 'contains "full"' in out
    assert world.calls() == []


def test_a_neutral_dry_run_shows_the_names_and_no_benchmark_variable(world, capsys, clock):  # AC-291.13
    qualify_all(clock)
    rc, out = cli(capsys, "--model", MODEL, "--dry-run")
    assert rc == 0 and "not neutral" not in out
    for label in ("sample repo name:", "sample repo description:", "clone path:", "commit:", "folder:"):
        assert label in out, label
    assert "CPLAT_BENCHMARK" not in out and "cplat-benchmark" not in out and "(benchmark)" not in out


# ---- AC-291.1, 4, 5, 6, 7, 11: one trial run through the command ---------------------------------------------------------------------

def trial(world, capsys, **kw):
    for k, v in kw.items():
        setattr(world, k, v)
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    return rc, out


def test_a_trial_runs_plain_three_times_and_writes_one_record_each(world, capsys, store):  # AC-291.11
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    rc, out = trial(world, capsys)
    assert rc == 0 and "due-dates: 3 of 3 trial runs passed" in out
    assert re.findall(r"^trial run (\d) of 3: due-dates", out, re.M) == ["1", "2", "3"]
    recs = [r["benchmark"] for r in comparison_records(store)]
    assert len(recs) == 3 and {b["setup"] for b in recs} == {"plain"} and {b["trial"] for b in recs} == {True}
    assert len({b["comparison"] for b in recs}) == 1 and sorted(b["round"] for b in recs) == [1, 2, 3]
    assert len(world.calls()) == 3


def test_a_finished_trial_run_is_not_started_again(world, capsys, store, clock):  # AC-291.11
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    seed(clock, "c1", "due-dates", "plain", trial=True, idx=1)
    rc, out = trial(world, capsys)
    assert rc == 0 and len(world.calls()) == 2 and "3 of 3 trial runs passed" in out


def test_a_run_record_carries_the_design_fields(world, capsys, store):  # AC-291.1
    import compare_tasks
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    assert trial(world, capsys)[0] == 0
    rec = comparison_records(store)[0]
    b = rec["benchmark"]
    task = compare_tasks.load("due-dates")[0]
    assert b["task"] == "due-dates" and b["model"] == MODEL and b["limits"] == {"minutes": 240, "cost_usd": 15}
    assert b["statement_sha"] == compare_tasks.statement_sha(task) and b["hidden_tests_sha"] == compare_tasks.hidden_tests_sha(task)
    assert b["permissions_sha"] == compare_tasks.permissions_sha(SETTINGS["permissions"])
    assert b["pr"]["number"] == 7 and b["grade"]["passed"] == b["grade"]["total"] == 4 and b["grade"]["error"] is None
    assert b["valid"] is True and b["invalid"] is None and rec["outcome"] == "done"
    assert b["loaded"] == world.loaded and b["prices_taken"]


def test_a_plain_session_has_none_of_the_foundry_and_nothing_personal(world, capsys, store, monkeypatch, tmp_path):  # AC-291.4
    import compare_tasks
    cplat_dir = tmp_path / "bin-with-cplat"
    cplat_dir.mkdir()
    (cplat_dir / "cplat").write_text(waiting.with_prelude("#!/bin/sh\n"))
    (cplat_dir / "cplat").chmod(0o755)
    monkeypatch.setenv("PATH", f"{cplat_dir}{os.pathsep}{os.environ['PATH']}")
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    assert trial(world, capsys)[0] == 0
    call = world.calls()[0]
    args = call["args"]
    assert "CLAUDE.md" not in call["ls"] and ".claude" not in call["ls"] and "app.py" in call["ls"]
    assert "--plugin-dir" not in args and "--strict-mcp-config" in args
    assert args[args.index("--setting-sources") + 1] == "project"
    assert json.loads(args[args.index("--mcp-config") + 1]) == {"mcpServers": {}}
    assert args[args.index("--model") + 1] == MODEL and args[args.index("--permission-mode") + 1] == "acceptEdits"
    assert args[args.index("-p") + 1] == compare_tasks.common(compare_tasks.load("due-dates")[0])
    assert call["env"]["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1" and "CPLAT_BENCHMARK" not in call["env"]
    assert str(cplat_dir) not in call["env"]["PATH"].split(os.pathsep)


def test_every_setup_runs_with_the_same_permission_rules_in_a_clone_without_claude_files(world, capsys, store):  # AC-291.6
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    assert trial(world, capsys)[0] == 0
    args = world.calls()[0]["args"]
    assert json.loads(args[args.index("--settings") + 1]) == {"permissions": SETTINGS["permissions"]}
    hidden = [c for c in world.log if "update-index" in c and "--skip-worktree" in c]
    assert any("CLAUDE.md" in c for c in hidden) and any(".claude/settings.json" in c for c in hidden)


def test_a_light_session_has_the_claude_md_without_agents_and_a_plugin_with_only_the_launcher_and_hooks(world, capsys, store, clock):  # AC-291.4
    import compare_tasks
    qualify_all(clock)
    seed_comparison(clock, skip={("build", "light", 3)})
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    rc, out = cli(capsys, "--model", MODEL)
    assert rc == 0 and "comparison c1 complete" in out
    (call,) = world.calls()
    args, env = call["args"], call["env"]
    assert ".claude" not in call["ls"] and call["claude_md"]
    assert "## Claude Code agents" not in call["claude_md"] and not re.search(r"/\w[\w-]*:\w|\b\w[\w-]*:coder", call["claude_md"])
    assert "## Checks" in call["claude_md"]
    plugin = args[args.index("--plugin-dir") + 1]
    assert plugin.endswith("/plugin/shared")
    files = call["plugin_files"]
    assert {".claude-plugin/plugin.json", "bin/cplat", "hooks/hooks.json"} <= set(files)
    assert not [f for f in files if f.split("/")[0] in ("agents", "commands", "skills")]
    assert env["CPLAT_RUN_PARENT"] and env["CPLAT_PLATFORM"] == str(core.PLATFORM_ROOT) and "CPLAT_BENCHMARK" not in env
    assert args[args.index("--setting-sources") + 1] == "project"
    assert args[args.index("-p") + 1] == compare_tasks.common(compare_tasks.load("build")[0])
    (new,) = [r["benchmark"] for r in comparison_records(store) if r["benchmark"]["task"] == "build" and r["benchmark"]["setup"] == "light"
              and r["benchmark"]["round"] == 3]
    assert new["trial"] is False and new["comparison"] == "c1"


# ---- AC-291.5: a run is marked invalid ------------------------------------------------------------------------------------------------

def invalid_of(store):
    return {(r["benchmark"]["valid"], r["benchmark"]["invalid"], r["outcome"]) for r in comparison_records(store)}


def test_a_main_model_that_is_not_the_asked_one_makes_the_run_invalid(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.loaded = world.loaded | {"model_ids": {"main": "claude-sonnet-5-5", "subagents": {}}}
    rc, out = trial(world, capsys)
    assert rc == 1 and invalid_of(store) == {(False, f"main model claude-sonnet-5-5 is not {MODEL}", "failed")}


def test_an_unreadable_loaded_list_makes_the_run_invalid(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.loaded = None
    rc, out = trial(world, capsys)
    assert rc == 1 and invalid_of(store) == {(False, "loaded list unreadable", "failed")}


def test_a_loaded_list_that_breaks_the_setup_makes_the_run_invalid(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.breaks = "plugin component"
    rc, out = trial(world, capsys)
    assert rc == 1 and invalid_of(store) == {(False, "loaded list breaks the setup: plugin component", "failed")}


def test_a_read_of_another_runs_pr_makes_the_run_invalid(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.forbidden = "read the public todo-api repo"
    rc, out = trial(world, capsys)
    assert rc == 1 and {(v, o) for v, _, o in invalid_of(store)} == {(False, "failed")}
    assert all("read the public todo-api repo" in r["benchmark"]["invalid"] for r in comparison_records(store))


def test_a_grading_fault_makes_the_run_invalid(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.test_rc = 127
    rc, out = trial(world, capsys)
    assert rc == 1
    assert all(r["benchmark"]["invalid"].startswith("grading failed") and r["benchmark"]["valid"] is False for r in comparison_records(store))


def test_an_invalid_run_is_run_again_by_the_next_start(world, capsys, store):  # AC-291.5
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.loaded = None
    assert trial(world, capsys)[0] == 1
    world.loaded = {"plugins": [], "agents": [], "commands": [], "hooks": [], "mcp_servers": [], "instruction_files": ["/clone/CLAUDE.md"],
                    "model_ids": {"main": MODEL, "subagents": {}}}
    n = len(world.calls())
    rc, out = trial(world, capsys)
    assert rc == 0 and len(world.calls()) == n + 3 and "3 of 3 trial runs passed" in out


# ---- AC-291.7: when a person is needed -----------------------------------------------------------------------------------------------

def person(store):
    return {(r["benchmark"]["person_needed"], r["benchmark"]["person_reason"], r["outcome"]) for r in comparison_records(store)}


def test_a_run_that_ends_without_a_new_pr_needs_a_person(world, capsys, store):  # AC-291.7
    world.prs = []
    _, out = trial(world, capsys)
    assert person(store) == {("yes", "no PR", "failed")}
    assert all(r["benchmark"]["grade"] is None and r["benchmark"]["valid"] for r in comparison_records(store))
    assert re.search(r"due-dates plain: not passed, [\d.]+ min, USD [\d.]+, person needed: yes \(no PR\)", out)


def test_a_pr_whose_hidden_tests_fail_needs_no_person_and_counts_as_not_passed(world, capsys, store):  # AC-291.7
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    world.failing = ["test_due_on_invalid"]
    rc, out = trial(world, capsys)
    assert person(store) == {("no", None, "failed")}
    assert {tuple(r["benchmark"]["grade"]["failing"]) for r in comparison_records(store)} == {("test_due_on_invalid",)}
    assert "due-dates: 0 of 3 trial runs passed" in out
    assert re.search(r"due-dates plain: not passed, [\d.]+ min, USD [\d.]+, person needed: no", out)


def test_a_passing_run_needs_no_person(world, capsys, store):  # AC-291.7
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    _, out = trial(world, capsys)
    assert person(store) == {("no", None, "done")}
    assert re.search(r"due-dates plain: passed, [\d.]+ min, USD [\d.]+, person needed: no", out)


# ---- AC-291.8, AC-291.9: the report -------------------------------------------------------------------------------------------------

def report_json(capsys, *extra):
    rc, out = cli(capsys, "--report", *extra, "--json")
    assert rc == 0
    return json.loads(out)


def report_text(capsys, *extra):
    rc, out = cli(capsys, "--report", *extra)
    assert rc == 0
    return out


def passes_of(n_plain, n_light, n_full):
    """Nine runs per setup: the first n of the nine (task by task) pass."""
    out = {}
    for setup, n in (("plain", n_plain), ("light", n_light), ("full", n_full)):
        flags = [i < n for i in range(9)]
        for t, task in enumerate(TASKS):
            out[(task, setup)] = flags[t * 3:(t + 1) * 3]
    return out


def test_the_report_header_and_figures_per_setup_and_task(world, capsys, clock):  # AC-291.8
    qualify_all(clock, cost=50.0)
    seed_comparison(clock, passes=passes_of(4, 4, 4), costs={("build", "plain"): 2.0})
    out = report_text(capsys)
    assert SELECTION_NOTE in out and "comparison c1 of claude-opus-5-5" in out
    assert "abc1234" in out and "prices of 2026-11-21" in out
    for setup in SETUPS:
        assert re.search(rf"^{setup}: \d+ of 9 passed", out, re.M)
    assert re.search(r"build: \d of 3 passed, pass\^3 (yes|no); cost USD ", out)
    assert world.calls() == []


def test_the_json_report_has_the_figures_without_the_trial_runs(world, capsys, clock):  # AC-291.8
    qualify_all(clock, cost=50.0)
    seed_comparison(clock, passes=passes_of(9, 9, 9), costs={("build", "plain"): 2.0})
    seed(clock, "c1", "build", "light", idx=3, valid=False, invalid="network", cost=9.0)
    data = report_json(capsys)
    assert data["comparison"] == "c1" and data["model"] == MODEL and data["selection_note"] == SELECTION_NOTE
    cell = data["setups"]["plain"]["tasks"]["build"]
    assert cell["passed"] == 3 and cell["done"] == 3 and cell["pass_all"] is True
    assert cell["cost_usd"] == {"median": 2.0, "low": 2.0, "high": 2.0}                 # the trial runs (USD 50) are in no figure
    assert cell["model_ids"]["main"] == [MODEL] and len(cell["run_ids"]) == 3
    assert data["setups"]["light"]["tasks"]["build"]["invalid"] == 1
    assert {t["task"] for t in data["trials"]} == set(TASKS)
    assert all(t["qualified"] is True and t["passed"] == 2 and len(t["run_ids"]) == 3 and t["cost_usd"] == 150.0 for t in data["trials"])


def test_the_report_counts_invalid_runs_apart_and_the_runs_that_needed_a_person(world, capsys, clock):  # AC-291.8
    qualify_all(clock)
    seed_comparison(clock, skip={("build", "full", 3)})
    seed(clock, "c1", "build", "full", idx=3, valid=False, invalid="GitHub: rate limit")
    seed(clock, "c1", "build", "full", idx=3, pr=False, person="yes", reason="no PR")
    data = report_json(capsys)
    cell = data["setups"]["full"]["tasks"]["build"]
    assert cell["invalid"] == 1 and cell["person_needed"] == {"count": 1, "reasons": {"no PR": 1}} and cell["done"] == 3


def test_an_explicit_comparison_id_is_reported_and_the_default_is_the_newest(world, capsys, clock):  # AC-291.8
    qualify_all(clock, comparison="c1")
    seed_comparison(clock, comparison="c1")
    qualify_all(clock, comparison="c2")
    for t in TASKS:
        seed(clock, "c2", t, "plain", idx=1)
    assert report_json(capsys)["comparison"] == "c2"
    assert report_json(capsys, "c1")["comparison"] == "c1"


def pair(data, a, b):
    return next(p for p in data["pairs"] if (p["a"], p["b"]) == (a, b))


def test_a_gap_of_five_runs_is_clearly_better_and_full_gets_the_verdict(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, passes=passes_of(4, 4, 9))
    data = report_json(capsys)
    assert pair(data, "plain", "full")["clear"] and pair(data, "light", "full")["clear"] and not pair(data, "plain", "light")["clear"]
    assert data["verdict"] == "full clearly better than light and plain" and data["valid_runs"] == 27 and data["too_easy"] is False
    out = report_text(capsys)
    assert "plain vs full: 4 of 9 vs 9 of 9 passed: full clearly better" in out
    assert "plain vs light: 4 of 9 vs 4 of 9 passed: no clear difference (4 of 9 vs 4 of 9): nine runs per setup cannot show a smaller gap" in out
    assert out.rstrip().splitlines()[-1] == "full clearly better than light and plain"


def test_a_gap_of_four_is_no_clear_difference(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, passes=passes_of(2, 3, 6))
    data = report_json(capsys)
    assert not pair(data, "plain", "full")["clear"] and not pair(data, "light", "full")["clear"]
    assert data["verdict"] == "no decision: the difference is within noise"
    assert report_text(capsys).rstrip().splitlines()[-1] == "no decision: the difference is within noise"


def test_the_verdict_is_the_first_line_that_applies(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, passes=passes_of(5, 5, 5))
    assert report_json(capsys)["verdict"] == "plain did at least as well as light and full"
    qualify_all(clock, comparison="c2")
    seed_comparison(clock, comparison="c2", passes=passes_of(2, 7, 6))
    assert report_json(capsys, "c2")["verdict"] == "light did at least as well as full"


def test_when_every_run_passed_the_report_says_the_tasks_are_too_easy(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock)
    data = report_json(capsys)
    assert data["too_easy"] is True and data["verdict"] == "plain did at least as well as light and full"
    lines = report_text(capsys).rstrip().splitlines()
    assert lines[-2:] == ["plain did at least as well as light and full", "every run passed: these tasks are too easy to show a quality difference"]


def test_an_incomplete_comparison_prints_the_figures_and_no_decision(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, skip={("due-dates", "light", 2)})
    out = report_text(capsys)
    assert out.rstrip().splitlines()[-1] == "no decision: 26 of 27 valid runs"
    assert " vs " not in out and re.search(r"^plain: \d+ of 9 passed", out, re.M)
    assert report_json(capsys)["verdict"] == "no decision: 26 of 27 valid runs"


def test_a_metric_differs_only_when_the_medians_are_further_apart_than_the_larger_spread(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, costs={("build", "plain"): 1.0, ("build", "light"): 5.0, ("due-dates", "plain"): 1.0, ("due-dates", "light"): 1.0})
    data = report_json(capsys)
    p = pair(data, "plain", "light")
    assert p["tasks"]["build"]["cost_usd"] == "a lower" and p["tasks"]["due-dates"]["cost_usd"] == "none"
    assert p["tasks"]["build"]["tokens"] == "none" and p["tasks"]["build"]["minutes"] == "none"
    assert "build: cost different (plain lower)" in report_text(capsys)


def test_a_metric_differs_only_when_strictly_above_the_larger_spread(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    # plain: cost spread 2 (median 2); light spread 1: median 3 (diff 1, below), 4 (diff 2, at), 5 (diff 3, above)
    seed_comparison(clock, costs={("build", "plain"): [1.0, 2.0, 3.0], ("due-dates", "plain"): [1.0, 2.0, 3.0],
                                  ("existing-change", "plain"): [1.0, 2.0, 3.0],
                                  ("build", "light"): [2.5, 3.0, 3.5], ("due-dates", "light"): [3.5, 4.0, 4.5],
                                  ("existing-change", "light"): [4.5, 5.0, 5.5]})
    p = pair(report_json(capsys), "plain", "light")
    assert [p["tasks"][t]["cost_usd"] for t in TASKS] == ["none", "none", "a lower"]


def test_the_direction_of_a_clear_gap_and_the_verdict_when_plain_is_best(world, capsys, clock):  # AC-291.9
    qualify_all(clock)
    seed_comparison(clock, passes=passes_of(9, 4, 4))
    data = report_json(capsys)
    p = pair(data, "plain", "full")
    assert p["clear"] and p["passed_a"] == 9 and p["passed_b"] == 4
    assert pair(data, "plain", "light")["clear"] and not pair(data, "light", "full")["clear"]
    assert data["verdict"] == "plain did at least as well as light and full"
    out = report_text(capsys)
    assert "plain vs full: 9 of 9 vs 4 of 9 passed: plain clearly better" in out
    assert out.rstrip().splitlines()[-1] == "plain did at least as well as light and full"


def test_the_report_text_shows_median_and_spread_of_cost_tokens_and_minutes(world, capsys, clock):  # AC-291.8
    qualify_all(clock, cost=50.0)
    skip = {("build", s, r) for s in ("plain", "full") for r in (1, 2, 3)}
    seed_comparison(clock, skip=skip)
    for i, (cost, tokens, minutes) in enumerate(((1.0, 1000, 10.0), (2.0, 2000, 20.0), (4.0, 4000, 40.0)), start=1):
        seed(clock, "c1", "build", "plain", idx=i, cost=cost, tokens=tokens, minutes=minutes)
    seed(clock, "c1", "build", "full", idx=1, subagents={"component:coder": "claude-sonnet-5-5"})
    seed(clock, "c1", "build", "full", idx=2, passed=3, failing=["test_x"], person="yes", reason="limit",
         subagents={"component:coder": "claude-sonnet-5-5"})
    seed(clock, "c1", "build", "full", idx=3, pr=False, person="yes", reason="no PR", subagents={"component:coder": "claude-haiku-5-5"})
    out = report_text(capsys)
    plain_build = next(ln for ln in out.splitlines() if ln.strip().startswith("build:") and "cost USD 2" in ln)
    assert re.search(r"cost USD 2(\.0+)? \(1(\.0+)?–4(\.0+)?\)", plain_build)
    assert re.search(r"tokens 2,?000 \(1,?000–4,?000\)", plain_build)
    assert re.search(r"minutes 20(\.0+)? \(10(\.0+)?–40(\.0+)?\)", plain_build)
    full_build = next(ln for ln in out.splitlines() if ln.strip().startswith("build:") and "person needed 2" in ln)
    assert "limit 1" in full_build and "no PR 1" in full_build
    assert "subagents component:coder claude-sonnet-5-5" in full_build and "main claude-opus-5-5" in full_build
    assert "trials:" in out and re.search(r"build: 2 of 3 passed, qualified, USD 150(\.0+)?", out)
    cell = report_json(capsys)["setups"]["plain"]["tasks"]["build"]
    assert cell["cost_usd"] == {"median": 2.0, "low": 1.0, "high": 4.0}
    assert cell["tokens"] == {"median": 2000, "low": 1000, "high": 4000}
    assert cell["minutes"] == {"median": 20.0, "low": 10.0, "high": 40.0}
    sub = report_json(capsys)["setups"]["full"]["tasks"]["build"]["model_ids"]["subagents"]
    assert "component:coder" in sub and "claude-sonnet-5-5" in json.dumps(sub) and "claude-haiku-5-5" in json.dumps(sub)


def test_a_trial_run_carries_the_id_of_the_open_comparison(world, capsys, store, clock):  # AC-291.11
    world.prs = [{"number": 7, "headRefOid": "b" * 40, "headRefName": "feature/x", "state": "OPEN"}]
    seed(clock, "c9", "build", "plain", trial=True, idx=1, valid=False, invalid="network")
    rc, out = trial(world, capsys)
    assert rc == 0
    new = [r["benchmark"] for r in comparison_records(store) if r["benchmark"]["task"] == "due-dates"]
    assert len(new) == 3 and {b["comparison"] for b in new} == {"c9"}


def test_a_description_with_a_refused_word_is_a_hit_of_the_command(world, capsys):  # AC-291.13
    world.description = "A bench copy of the todo service"
    rc, out = cli(capsys, "--trial", "due-dates", "--model", MODEL)
    assert rc == 1 and re.search(r'not neutral: sample repo description "[^"]*bench[^"]*" of due-dates contains "bench"', out)
    assert world.calls() == []


def test_foundry_variables_and_the_spec_commit_are_not_hits(world, capsys, clock):  # AC-291.13
    qualify_all(clock)
    rc, out = cli(capsys, "--model", MODEL, "--dry-run")
    assert rc == 0 and "not neutral" not in out
    light = out.split("== build light ==")[1].split("== ")[0]
    assert re.search(r"^\s*env CPLAT_RUN_PARENT=", light, re.M) and re.search(r"^\s*env CPLAT_PLATFORM=", light, re.M)
    full = out.split("== build full ==")[1].split("== ")[0]
    assert re.search(r'commit: \w{7} "docs\(spec\): [^"]+" by Maintainer ', full)
