"""Spec 297 acceptance tests: the probe step (`preflight_subagents.check`) as `preflight.check` calls it: AC-297.2 (one session with the
run's flags, the pass line), AC-297.3 (a refusal fails with the role, the command, the worktree, the text and one fix), AC-297.5 (the
limits, the network, the cost in the run log), AC-297.6 (the 60-minute cache), AC-297.7 (the order; `check_repo` has no probe).

The session is the seam `preflight_session.run` (probe_support.Probe); the cache lives under the test's XDG_CACHE_HOME.
"""
import pytest

import runs
from pf207_support import fix_of, mod
from probe_support import Probe, RUN_ARGV, git_out, plan_of, prompt_of
from test_runs import clock, mem, store  # noqa: F401  (fixtures)
from units131_support import SPEC_ID

DENIED = "Permission to use Bash with command {c} has been denied."
GUARD = ("cd to '/outside/dir' was blocked. For security, Claude Code may only change directories to the allowed working "
         "directories for this session")
REFUSED = ("coder", "git add src/x.py")
N_AGENTS, N_COMMANDS = 5, 13             # coder 4, tester 3, reviewer, security and quality 2 each


@pytest.fixture()
def p(tmp_path, monkeypatch, store):  # noqa: F811
    world = Probe(tmp_path, monkeypatch)
    world.rid = runs.start("headless", repo="acme/shop-api")
    world.ctx_kw = {"run_id": world.rid}
    return world


def step(p, **kw):
    return p.step(p.ctx(**p.ctx_kw, **kw))


def section(p):
    return runs.active(p.rid)["preflight"]["probe"]


def lines(capsys):
    return capsys.readouterr().out.splitlines()


def refuse(p, *pairs, text=DENIED):
    p.answer["refuse_by_denial"] = {pair: text.format(c=pair[1]) if "{c}" in text else text for pair in pairs}


# ---------------- AC-297.2: one session with the run's flags ----------------

def test_a_probe_that_passes_prints_the_pass_line_and_goes_on_ac_297_2(p, capsys):  # AC-297.2
    assert step(p) is None
    assert f"preflight: probe passed ({N_AGENTS} agents, {N_COMMANDS} commands)" in lines(capsys)
    assert p.sessions() == 1 and section(p)["state"] == "passed"


def test_the_probe_session_gets_the_flags_of_the_run_and_the_run_environment_ac_297_2(p):  # AC-297.2
    step(p)
    argv, cwd, env = p.calls[0]
    for flag in ("--permission-mode", "--plugin-dir", "--add-dir", "--settings", "--output-format"):
        assert argv[argv.index(flag) + 1] == RUN_ARGV[RUN_ARGV.index(flag) + 1]
    assert argv[argv.index("--allowedTools"):] == RUN_ARGV[RUN_ARGV.index("--allowedTools"):]
    assert argv[argv.index("--max-budget-usd") + 1] == "0.30" and "--session-id" in argv
    assert argv[argv.index("--model") + 1] == "haiku"
    assert prompt_of(argv) != RUN_ARGV[2] and cwd == p.repo and env["CPLAT_HEADLESS"] == "1"


def test_each_agent_is_started_from_its_type_in_a_worktree_of_its_own_ac_297_2(p):  # AC-297.2
    step(p)
    prompt = prompt_of(p.calls[0][0])
    plan = plan_of(prompt)
    assert [(a["role"], a["type"]) for a in plan["agents"]] == [("coder", "svc:coder"), ("tester", "svc:tester"), ("reviewer", "svc:reviewer"),
                                                                 ("security", "shared:security"), ("quality", "shared:quality")]
    assert 'isolation = "worktree"' in prompt and "Agent tool" in prompt


def test_a_step_without_a_session_command_starts_no_probe_ac_297_2(p, capsys):  # AC-297.2
    assert p.step(p.ctx(session_argv=[])) is None                    # a `check_repo` context: the static checks only
    assert p.sessions() == 0 and not [ln for ln in lines(capsys) if ln.startswith(("probe", "preflight: probe"))]


# ---------------- AC-297.3: a refusal ----------------

def test_a_refused_command_fails_with_role_command_worktree_text_and_one_fix_ac_297_3(p):  # AC-297.3
    refuse(p, REFUSED)
    category, detail = step(p)
    worktree = f"{p.repo}/.claude/worktrees/agent-coder"
    assert category == "subagent-probe"
    assert detail.startswith(f'coder was refused "git add src/x.py" in {worktree} ({DENIED.format(c="git add src/x.py")}): ')
    fix = fix_of(detail)
    assert fix == f'add "Bash(git add *)" to permissions.allow in {p.repo}/.claude/settings.json' and ": " not in fix


def test_a_deny_rule_is_named_with_its_file_and_a_run_rule_says_run_attended_ac_297_3(p):  # AC-297.3
    path = p.env.set_layer("user", {"permissions": {"deny": ["Bash(git add:*)"]}})
    refuse(p, REFUSED)
    assert fix_of(step(p)[1]) == f'remove or narrow "Bash(git add:*)" in {path}'


def test_a_run_deny_rule_says_run_the_command_attended_ac_297_3(p):  # AC-297.3
    refuse(p, REFUSED)
    run_rules = p.ctx(deny=["Bash(git add *)"], **p.ctx_kw)
    assert fix_of(p.step(run_rules)[1]) == "run the command attended"


def test_a_folder_outside_the_working_folders_is_fixed_with_add_dir_ac_297_3(p):  # AC-297.3
    p.answer["refuse"] = {("reviewer", "git diff main...HEAD"): GUARD}
    category, detail = step(p)
    assert category == "subagent-probe" and 'reviewer was refused "git diff main...HEAD" in ' in detail
    assert fix_of(detail) == "pass /outside/dir with --add-dir"


def test_an_agent_that_cannot_be_started_names_its_definition_ac_297_3(p):  # AC-297.3
    p.answer["not_started"] = {"tester"}
    category, detail = step(p)
    definition = next(a.path for a in p.agents() if a.role == "tester")
    assert category == "subagent-probe"
    assert detail.startswith(f"tester could not be started in {p.repo}/.claude/worktrees (")
    assert fix_of(detail) == f"check the tester definition {definition} (project), or pass its plugin with --plugin-dir"


def test_an_agent_a_deny_rule_names_is_fixed_by_removing_the_rule_ac_297_3(p):  # AC-297.3
    path = p.env.set_layer("user", {"permissions": {"deny": ["Agent(svc:tester)"]}})
    p.answer["not_started"] = {"tester"}
    assert fix_of(step(p)[1]) == f'remove "Agent(svc:tester)" from {path}'


def test_a_command_the_agent_did_not_try_fails_and_says_so_ac_297_3(p):  # AC-297.3
    p.answer["skip"] = {("quality", "git log --oneline main..HEAD")}
    category, detail = step(p)
    assert category == "subagent-probe"
    assert detail == (f'quality did not try "git log --oneline main..HEAD" in {p.repo}/.claude/worktrees/agent-quality: '
                      "run again; if it repeats, run the command attended")


def test_several_refusals_name_the_first_and_count_the_rest_and_the_log_lists_all_ac_297_3(p):  # AC-297.3
    refuse(p, ("coder", "git add src/x.py"), ("tester", "git add src/x.py"), ("reviewer", "git diff main...HEAD"))
    category, detail = step(p)
    assert category == "subagent-probe" and detail.startswith('coder was refused "git add src/x.py" in ')
    assert detail.endswith(" (+2 more refused; see the run log)") and "\n" not in detail
    log = section(p)
    assert log["state"] == "refused"
    assert [(r["role"], r["command"]) for r in log["refusals"]] == [("coder", "git add src/x.py"), ("tester", "git add src/x.py"),
                                                                   ("reviewer", "git diff main...HEAD")]
    assert all(r["refusal"] and r["fix"] and r["worktree"] for r in log["refusals"])


def test_the_run_log_keeps_the_probe_lines_and_the_agents_ac_297_1(p):  # AC-297.1
    step(p)
    log = section(p)
    assert len(log["lines"]) == N_AGENTS and log["lines"][0].startswith("probe: coder: ") and log["model"] == "haiku"
    assert [a["role"] for a in log["agents"]] == ["coder", "tester", "reviewer", "security", "quality"]
    assert log["agents"][0]["worktree"].endswith("agent-coder") and log["agents"][2]["commands"][0] == "git diff main...HEAD"
    assert log["at"] and log["session_id"]


# ---------------- AC-297.5: limits, network, cost ----------------

def test_a_probe_that_hits_the_limit_fails_with_the_fixed_detail_ac_297_5(p):  # AC-297.5
    ps = mod("preflight_session")
    p.outcome = ps.Outcome(lines=[], stderr="", returncode=None, timed_out=True)
    assert step(p) == ("subagent-probe", "the probe did not finish within 300 s (or USD 0.30): run again after 60 min; "
                                         "if it repeats, run the command attended")
    assert section(p)["state"] == "limit"


def test_a_budget_stop_is_the_same_failure_ac_297_5(p):  # AC-297.5
    p.answer["subtype"] = "error_max_budget_usd"
    category, detail = step(p)
    assert category == "subagent-probe" and detail.startswith("the probe did not finish within 300 s (or USD 0.30): run again after 60 min")


def test_a_probe_without_a_network_fails_as_the_model_call_does_and_is_not_cached_ac_297_5(p):  # AC-297.5
    ps = mod("preflight_session")
    p.outcome = ps.Outcome(lines=[], stderr="error connecting to api.anthropic.com: getaddrinfo ENOTFOUND", returncode=1, timed_out=False)
    category, detail = step(p)
    assert category == "model-unreachable" and detail.startswith("could not reach the model API (")
    assert fix_of(detail) == "check the network, then run again"
    p.outcome = None
    assert step(p) is None and p.sessions() == 2                      # the offline probe counts for nothing in the 60 minutes


def test_a_session_that_fails_for_another_reason_is_a_session_error_ac_297_5(p):  # AC-297.5
    ps = mod("preflight_session")
    p.outcome = ps.Outcome(lines=[], stderr="Invalid API key\n", returncode=1, timed_out=False)
    assert step(p) == ("subagent-probe", "the probe session failed (Invalid API key): run again; if it repeats, run the command attended")


def test_the_probe_cost_and_tokens_are_in_the_run_log_and_not_in_the_budget_ac_297_5(p):  # AC-297.5
    runs.set_section(p.rid, "preflight", {"model_calls": [{"model": "sonnet"}]})
    p.answer["cost"] = 0.12
    assert step(p) is None
    log = runs.active(p.rid)["preflight"]
    assert log["model_calls"] == [{"model": "sonnet"}]               # merged into the section, not replacing it
    probe = log["probe"]
    assert probe["cost_usd"] == 0.12 and probe["input_tokens"] == 100 and probe["output_tokens"] == 20
    assert {"cache_read_input_tokens", "cache_creation_input_tokens", "duration_s"} <= set(probe)
    used = (runs.active(p.rid).get("budget") or {}).get("used") or {}
    assert used.get("invocations", 0) == 0 and used.get("cost", 0) == 0


# ---------------- AC-297.6: the cache ----------------

def test_a_probe_that_passed_is_not_repeated_while_nothing_changed_ac_297_6(p, capsys):  # AC-297.6
    assert step(p) is None
    capsys.readouterr()
    assert step(p) is None
    assert p.sessions() == 1
    out = lines(capsys)
    assert "preflight: probe passed 0 min ago; not repeated" in out
    assert not [ln for ln in out if ln.startswith("preflight: probe passed (")]
    assert section(p)["state"] == "cached-passed"


def test_a_probe_that_failed_fails_again_with_the_same_detail_and_no_session_ac_297_6(p):  # AC-297.6
    refuse(p, REFUSED)
    first = step(p)
    again = step(p)
    assert first is not None and again == first and p.sessions() == 1
    assert section(p)["state"] == "cached-failed"


@pytest.mark.parametrize("before", ["pass", "fail"])
def test_changed_inputs_go_on_without_a_probe_and_say_so_ac_297_6(p, capsys, before):  # AC-297.6
    if before == "fail":
        refuse(p, REFUSED)
    step(p)
    capsys.readouterr()
    git_out(p.repo, "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "--allow-empty", "-m", "new commit")
    assert step(p) is None
    assert p.sessions() == 1
    assert "preflight: probe skipped: last probe 0 min ago, inputs changed" in lines(capsys)
    assert section(p)["state"] == "skipped"                          # not a run whose probe passed


def test_a_changed_setting_or_run_flag_also_skips_the_probe_ac_297_6(p, capsys):  # AC-297.6
    step(p)
    capsys.readouterr()
    p.env.set_layer("user", {"env": {"A": "1"}})
    assert step(p) is None
    assert "preflight: probe skipped: last probe 0 min ago, inputs changed" in lines(capsys)
    capsys.readouterr()
    assert p.step(p.ctx(**p.ctx_kw, add_dirs=["/more"])) is None
    assert "preflight: probe skipped: last probe 0 min ago, inputs changed" in lines(capsys)
    assert p.sessions() == 1


def test_the_unit_worktrees_of_one_clone_share_the_probe_ac_297_6(p, tmp_path, capsys):  # AC-297.6
    step(p)
    unit = tmp_path / "unit"
    git_out(p.repo, "worktree", "add", "-q", "-b", "feature/unit", str(unit))
    mod("preflight_subagents")
    p.env.arm()
    got = mod("preflight_subagents").check(unit, p.command, [SPEC_ID], p.agents(), p.ctx(**p.ctx_kw, add_dirs=[str(unit)]))
    assert got is None and p.sessions() == 1
    assert "preflight: probe passed 0 min ago; not repeated" in lines(capsys)


def test_an_interrupted_probe_leaves_no_answer_ac_297_6(p):  # AC-297.6
    p.error = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        step(p)
    p.error = None
    assert step(p) is None and p.sessions() == 2


# ---------------- AC-297.7: the order ----------------

def test_check_repo_of_a_system_ship_starts_no_probe_ac_297_7(p):  # AC-297.7
    mod("preflight_subagents")
    p.env.arm()
    assert mod("preflight").check_repo(p.repo, "acme/shop-api", run=p.ctx(**p.ctx_kw)) is None
    assert p.sessions() == 0


def test_the_probe_starts_only_after_the_other_checks_passed_ac_297_7(p):  # AC-297.7
    p.seams.script["*"] = {"ok": False, "error": "Invalid API key", "offline": False}
    f = p.full(p.ctx(**p.ctx_kw))
    assert f.category == "model-unreachable" and p.sessions() == 0     # the model call (AC-207.6) comes first
    p.seams.script["*"] = {}
    p.env.set_layer("user", {"permissions": {"deny": ["Bash(git add:*)"]}})
    assert p.full(p.ctx(**p.ctx_kw)).category == "subagent-tools" and p.sessions() == 0
    p.env.set_layer("user", {})
    assert p.full(p.ctx(**p.ctx_kw)) is None
    assert p.sessions() == 1 and p.seams.calls, "the model call came before the probe"


def test_a_probe_failure_is_a_failure_in_the_format_of_the_other_categories_ac_297_7(p):  # AC-297.7
    refuse(p, REFUSED)
    f = p.full(p.ctx(**p.ctx_kw))
    assert f.category == "subagent-probe"
    assert f.line() == f"preflight failed: subagent-probe: {f.detail}" and "\n" not in f.line()
    assert f.reason() == "preflight failed: subagent-probe"
    assert fix_of(f.line()) and ": " not in fix_of(f.line())
