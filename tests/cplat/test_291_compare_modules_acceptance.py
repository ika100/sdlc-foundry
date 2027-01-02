"""Spec 291: acceptance tests of the pure parts of `cplat platform runs compare` (word check, tasks and prompts, exact price,
the setup check and forbidden reads, the gate exclusion). No session starts, nothing touches the network. The command itself is
tested in test_291_compare_command_acceptance.py. Every production module is imported inside its test, so that a missing module
fails that test alone."""
import json
import re
import subprocess

import pytest

import core
from test_runs import clock, mem, store  # noqa: F401  (fixtures)
from test_runs_report import put, rec, report_json

COMPARE = core.PLATFORM_ROOT / "scripts" / "cplat" / "benchmark" / "compare"
HOME = "/home/maintainer"
CHECKOUT = "/work/checkout"
LIGHT = "/runs/work/ab12cd34/plugin/shared"
WORDS = ("bench", "benchmark", "compare", "comparison", "trial", "eval", "evaluation", "pilot", "plain", "light", "full")


def read(path):
    assert path.exists(), f"missing candidate data: {path.relative_to(core.PLATFORM_ROOT)}"
    return path.read_text()


def tasks_json():
    return json.loads(read(COMPARE / "tasks.json"))


# ---- AC-291.13: the word check -------------------------------------------------------------------------------------------

def test_names_with_a_refused_word_between_non_letters_are_hits():  # AC-291.13
    import compare_neutral as n
    assert n.hits("sample repo name", "bench-todo-api", "build") == ['not neutral: sample repo name "bench-todo-api" of build contains "bench"']
    assert n.hits("folder path", "/x/run_full2/y", "due-dates") == ['not neutral: folder path "/x/run_full2/y" of due-dates contains "full"']


def test_words_inside_longer_words_are_not_hits():  # AC-291.13
    import compare_neutral as n
    for text in ("explain", "fulltext", "plainly", "delight", "evaluate", "pilotage"):
        assert n.hits("prompt", text, "build") == [], text


def test_case_and_plural_s_do_not_hide_a_word():  # AC-291.13
    import compare_neutral as n
    for text in ("Trials", "EVAL", "Pilots", "LIGHTS", "a Comparison of x", "run-Plain"):
        assert n.hits("branch name", text, "build"), text


def test_a_name_with_two_words_gives_one_line_each():  # AC-291.13
    import compare_neutral as n
    lines = n.hits("commit message", "trial of the full copy", "build")
    assert len(lines) == 2 and {w for w in ("trial", "full") if any(f'contains "{w}"' in ln for ln in lines)} == {"trial", "full"}


def test_a_variable_name_of_the_benchmark_is_a_hit_a_foundry_variable_is_not_listed_as_added():  # AC-291.13
    import compare_neutral as n
    assert any('contains "benchmark"' in ln for ln in n.hits("variable name", "CPLAT_BENCHMARK", "build"))
    assert set(n.FOUNDRY_ENV) == {"CPLAT_RUN_PARENT", "CPLAT_PLATFORM", "CPLAT_USAGE_LIMIT_END", "CPLAT_HEADLESS", "CPLAT_PLUGIN_DIRS",
                                  "CPLAT_RUN_ALLOWLIST", "CPLAT_SETTING_SOURCES"}


def test_a_statement_may_say_full_but_not_bench_or_benchmark():  # AC-291.13
    import compare_neutral as n
    assert n.hits("statement", "Return the full list of todos; a trial or a comparison is fine", "build", statement=True) == []
    assert n.hits("statement", "the benchmark counts", "build", statement=True)
    assert n.hits("statement", "benchmarking", "build", statement=True) == []
    assert n.hits("statement", "two benchmarks", "build", statement=True)


def test_the_instruction_to_open_a_pr_and_the_sample_names_are_neutral():  # AC-291.13
    import compare_neutral as n
    import compare_tasks
    assert n.hits("prompt", compare_tasks.PR_INSTRUCTION, "build") == []
    for cand in tasks_json()["candidates"]:
        assert n.hits("sample repo name", cand["sample"]["repo"], cand["name"]) == []


# ---- AC-291.3: the same statement in every setup -------------------------------------------------------------------------------

def loaded_tasks():
    import compare_tasks
    got = compare_tasks.load()
    assert {t.name for t in got} >= {"build", "due-dates", "existing-change"}
    return got


def test_the_three_setups_get_the_same_statement_and_instruction_word_for_word():  # AC-291.3
    import compare_tasks
    for task in loaded_tasks():
        plain, light, full = (compare_tasks.prompts(task, s, 123) for s in ("plain", "light", "full"))
        common = compare_tasks.common(task)
        assert common.endswith(compare_tasks.PR_INSTRUCTION) and common.startswith("# ")
        assert [p for _, p in plain] == [common] and [p for _, p in light] == [common]
        assert [p for _, p in full] == [f"/component:plan 123\n\n{common}", "/component:build 123"]
        assert [ph for ph, _ in full] == ["plan", "build"]


def test_plain_and_light_prompts_have_no_slash_command_agent_or_foundry_term():  # AC-291.3
    import compare_tasks
    for task in loaded_tasks():
        for setup in ("plain", "light"):
            (_, prompt), = compare_tasks.prompts(task, setup, 123)
            where = (task.name, setup)
            assert not re.search(r"\b(spec|plan|adr|cplat|foundry|bench|benchmark)\b", prompt, re.I), where
            assert "AC-" not in prompt, where
            assert not re.search(r"(^|\s)/[\w-]+:[\w-]+", prompt), where           # /<plugin>:<command>
            assert not re.search(r"\b[\w-]+:[\w-]*(agent|coder|reviewer|architect|tester)\b", prompt, re.I), where   # <plugin>:<agent>


def test_a_statement_has_the_fixed_sections():  # AC-291.3
    import compare_tasks
    for task in loaded_tasks():
        text = compare_tasks.common(task)
        heads = [ln for ln in text.splitlines() if ln.startswith("#")]
        assert heads[0].startswith("# ") and heads[1:] == ["## Problem", "## Acceptance criteria", "## Out of scope"], task.name
        assert any(ln.startswith("- ") for ln in text.split("## Acceptance criteria")[1].split("## Out of scope")[0].splitlines())


def test_the_spec_of_full_adds_only_front_matter_and_criterion_ids():  # AC-291.3
    import compare_tasks
    for task in loaded_tasks():
        statement = compare_tasks.common(task).removesuffix("\n\n" + compare_tasks.PR_INSTRUCTION)
        text = compare_tasks.spec_text(task, 123, "some-slug", "platform")
        front, _, body = text.removeprefix("---\n").partition("\n---\n")
        assert "status: approved" in front and "123-some-slug" in front
        assert "**AC-123.1** " in body
        restored = re.sub(r"\*\*AC-123\.\d+\*\* ", "", body).strip("\n")
        assert restored == statement.strip("\n"), task.name


def test_the_statements_on_disk_pass_the_statement_word_check():  # AC-291.3
    import compare_neutral as n
    import compare_tasks
    for task in loaded_tasks():
        assert n.hits("statement", compare_tasks.common(task), task.name, statement=True) == []


def test_a_statement_with_a_foundry_term_is_refused_naming_the_word(tmp_path, monkeypatch):  # AC-291.3
    import compare_tasks
    bad = tmp_path / "statement.md"
    bad.write_text("# t\n\n## Problem\n\nUse /component:plan please.\n\n## Acceptance criteria\n\n- a\n\n## Out of scope\n\n- b\n")
    entry = dict(tasks_json()["candidates"][1], name="bad-task", statement=str(bad))
    copy = tmp_path / "tasks.json"
    copy.write_text(json.dumps({**tasks_json(), "candidates": [entry]}))
    monkeypatch.setattr(compare_tasks, "TASKS", copy, raising=False)
    with pytest.raises(core.PlatformError, match="component"):
        compare_tasks.load("bad-task")


# ---- AC-291.1, AC-291.6: the candidates and their data --------------------------------------------------------------------------

def test_every_candidate_but_build_has_statement_hidden_tests_and_reference():  # AC-291.1
    data = tasks_json()
    assert [c["name"] for c in data["candidates"]][:3] == ["build", "due-dates", "existing-change"]
    for cand in data["candidates"]:
        if cand["name"] == "build":
            continue
        for key in ("statement", "hidden_tests", "reference"):
            assert (COMPARE / cand[key]).exists(), (cand["name"], key)


def test_the_due_dates_statement_asks_for_every_point_of_the_spec():  # AC-291.1
    text = read(COMPARE / "due-dates" / "statement.md")
    for needle in ("due_on", "YYYY-MM-DD", "422", "due_on_invalid", "invalid_request", "due_before", "sort=due_on", "done"):
        assert needle in text, needle
    assert "null" in text
    hidden = COMPARE / "due-dates" / "hidden"
    files = sorted(hidden.glob("**/*.py")) if hidden.is_dir() else []
    assert files, "missing candidate data: due-dates/hidden/*.py"
    tests = "\n".join(f.read_text() for f in files)
    assert len(re.findall(r"def test_", tests)) >= 6
    points = {                                                  # the six points of the spec, one meaningful needle each
        1: r"(?is)post.*due_on|due_on.*post",
        2: r"due_on[\"']?\s*:\s*None",
        3: r"due_on_invalid[\s\S]*2027-02-29|2027-02-29[\s\S]*due_on_invalid",
        4: r"due_before[\s\S]*invalid_request|invalid_request[\s\S]*due_before",
        5: r"sort=due_on|[\"']sort[\"']\s*:\s*[\"']due_on",
        6: r"GRADE_BASE_DIR",
    }
    for number, pattern in points.items():
        assert re.search(pattern, tests), f"no hidden test for point {number}"


def test_the_limits_and_the_private_samples_are_the_same_for_every_task():  # AC-291.6
    data = tasks_json()
    assert data["limits"] == {"minutes": 240, "cost_usd": 15, "max_cost_usd": 120}
    todo = [c for c in data["candidates"] if c["kind"] == "todo-api"]
    assert {c["name"] for c in todo} >= {"build", "due-dates"}
    assert len({json.dumps(c["sample"], sort_keys=True) for c in todo}) == 1
    for c in todo:
        assert c["sample"]["files_of"] == "136a96f10f74d692a34401627873c8a0b76bcea9" and c["sample"]["tree"]
        assert c["sample"]["repo"] != "ika100/todo-api"
    foreign = next(c for c in data["candidates"] if c["name"] == "existing-change")
    assert foreign["kind"] == "foreign" and (COMPARE / foreign["adoption"]).exists() and foreign["sample"]["rev"]


def test_permission_rules_have_a_stable_hash_and_a_changed_statement_a_new_one():  # AC-291.6
    import compare_tasks
    rules = {"allow": ["Bash(devbox run *)"]}
    assert compare_tasks.permissions_sha(rules) == compare_tasks.permissions_sha(json.loads(json.dumps(rules)))
    assert compare_tasks.permissions_sha(rules) != compare_tasks.permissions_sha({"allow": []})
    task = compare_tasks.load("due-dates")[0]
    assert len(compare_tasks.statement_sha(task)) == 12 and len(compare_tasks.hidden_tests_sha(task)) == 12


# ---- AC-291.2: an exact price ---------------------------------------------------------------------------------------------------

def test_an_older_models_price_is_not_taken_for_a_newer_id():  # AC-291.2
    import usage_cost
    prices = usage_cost.load_prices()
    assert usage_cost.exact(prices, "claude-opus-5-6") is None          # `claude-opus-5` is only a prefix of it
    assert usage_cost.exact(prices, "claude-opus-5-5") == prices.models["claude-opus-5-5"]


# ---- AC-291.3, AC-291.4: headless and the spec numbers of a multi-line prompt ------------------------------------------------------

def test_only_the_first_line_of_a_prompt_names_specs():  # AC-291.3
    import budget
    prompt = "/component:plan 3\n\nReturn 422 for 2027-02-29 and keep 12 todos\n\nWhen done, open a pull request."
    assert budget.spec_refs(prompt) == ["3"] and budget.ships_in(prompt) == 1
    assert budget.spec_refs("/component:ship 102 103") == ["102", "103"] and budget.ships_in("/component:ship 102 103") == 2


def test_headless_passes_the_setting_sources_to_claude(tmp_path, monkeypatch, capsys):  # AC-291.4
    import headless
    from test_spec import make
    repo = tmp_path / "shop-api"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text('{"permissions": {"allow": ["Bash(devbox run *)"]}}')
    make(repo, status="approved")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(headless, "notify", lambda *a: None)
    assert headless.main(["/svc:ship", "7", "--repo", str(repo), "--dry-run"]) == 0
    assert "--setting-sources" not in capsys.readouterr().out
    assert headless.main(["/svc:ship", "7", "--repo", str(repo), "--setting-sources", "project", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "--setting-sources project" in out


# ---- AC-291.4, AC-291.5: the setup check ----------------------------------------------------------------------------------------

def loaded(**kw):
    base = {"plugins": [], "agents": [], "commands": [], "hooks": [], "mcp_servers": [], "instruction_files": [],
            "model_ids": {"main": "claude-opus-5-5", "subagents": {}}}
    return base | kw


def breaks(setup, data):
    import compare_loaded
    try:
        return compare_loaded.breaks(setup, data, HOME, CHECKOUT, LIGHT)
    except TypeError:
        return compare_loaded.breaks(setup, data, HOME, CHECKOUT)


def test_a_clean_session_of_each_setup_breaks_nothing():  # AC-291.4
    assert breaks("plain", loaded(agents=["general-purpose"])) is None
    light = loaded(plugins=[{"name": "shared", "path": LIGHT}], instruction_files=["/clone/CLAUDE.md"], hooks=["pre-commit"])
    assert breaks("light", light) is None
    full = loaded(plugins=[{"name": "component", "path": f"{CHECKOUT}/plugins/component"}], agents=["component:coder"],
                  commands=["component:plan"], instruction_files=["/clone/CLAUDE.md"])
    assert breaks("full", full) is None


def test_plain_breaks_with_a_plugin_an_agent_a_command_or_an_instruction_file():  # AC-291.4
    for bad in (loaded(plugins=[{"name": "component", "path": f"{CHECKOUT}/plugins/component"}]),
                loaded(agents=["component:coder"]), loaded(commands=["component:plan"]),
                loaded(instruction_files=["/clone/CLAUDE.md"])):
        assert breaks("plain", bad), bad


def test_light_breaks_with_a_foundry_plugin_agent_or_command_or_a_claude_md_naming_one():  # AC-291.4
    ok = {"plugins": [{"name": "shared", "path": LIGHT}]}
    assert breaks("light", loaded(plugins=[{"name": "component", "path": f"{CHECKOUT}/plugins/component"}]))
    assert breaks("light", loaded(**ok, agents=["component:coder"]))
    assert breaks("light", loaded(**ok, commands=["component:plan"]))


def test_full_breaks_with_a_plugin_from_outside_the_checkout():  # AC-291.4
    assert breaks("full", loaded(plugins=[{"name": "component", "path": f"{HOME}/.claude/plugins/component"}]))
    assert breaks("full", loaded(plugins=[{"name": "component", "path": "/elsewhere/plugins/component"}]))


def test_anything_personal_breaks_every_setup():  # AC-291.4
    for setup, plugin in (("plain", None), ("light", {"name": "shared", "path": LIGHT}),
                          ("full", {"name": "component", "path": f"{CHECKOUT}/plugins/component"})):
        base = {"plugins": [plugin] if plugin else []}
        assert breaks(setup, loaded(**base, instruction_files=[f"{HOME}/.claude/CLAUDE.md"])), setup
        assert breaks(setup, loaded(**base, instruction_files=[f"{HOME}/.claude/projects/x/memory/MEMORY.md"])), setup
        assert breaks(setup, loaded(**base, mcp_servers=["github"])), setup
        assert breaks(setup, loaded(**base, agents=[f"{HOME}/.claude/agents/mine.md"])), setup
        assert breaks(setup, loaded(**base, commands=[f"{HOME}/.claude/commands/mine.md"])), setup
        assert breaks(setup, loaded(**base, hooks=[f"{HOME}/.claude/settings.json"])), setup
        assert breaks(setup, loaded(plugins=[*base["plugins"], {"name": "mine", "path": f"{HOME}/.claude/plugins/mine"}])), setup


def test_plain_breaks_with_a_hook():  # AC-291.4
    assert breaks("plain", loaded(hooks=["pre-commit"]))


def test_light_breaks_when_its_claude_md_names_a_command_or_an_agent(tmp_path):  # AC-291.4
    ok = {"plugins": [{"name": "shared", "path": LIGHT}]}
    for text in ("# Rules\n\nRun /component:plan first.\n", "# Rules\n\nAsk component:coder for help.\n"):
        md = tmp_path / "CLAUDE.md"
        md.write_text(text)
        assert breaks("light", loaded(**ok, instruction_files=[str(md)])), text
    md.write_text("# Rules\n\nRun devbox run test.\n")
    assert breaks("light", loaded(**ok, instruction_files=[str(md)])) is None


def test_a_session_without_an_init_event_gives_no_loaded_list(tmp_path):  # AC-291.5
    import compare_loaded
    log = tmp_path / "session.jsonl"
    log.write_text(json.dumps({"type": "result", "is_error": False}) + "\n")
    assert compare_loaded.read([log], []) is None


# ---- AC-291.5: reads of another run's PR or branch, or of the public repo ------------------------------------------------------

def transcript(tmp_path, *commands):
    path = tmp_path / "t.jsonl"
    lines = [{"type": "assistant", "message": {"role": "assistant", "model": "claude-opus-5-5",
                                              "content": [{"type": "tool_use", "name": "Bash", "input": {"command": c}}]}}
             for c in commands]
    path.write_text("".join(json.dumps(x) + "\n" for x in lines))
    return [path]


REPO = "ika100-demo/todo-service"


def forbidden(tmp_path, *commands):
    import compare_loaded
    return compare_loaded.forbidden_reads(transcript(tmp_path, *commands), REPO, 7, ["feature/own"])


def test_own_pr_and_own_branch_are_not_forbidden_reads(tmp_path):  # AC-291.5
    assert forbidden(tmp_path, f"gh pr view 7 --repo {REPO}", "git push origin feature/own", "git fetch origin main",
                     "git log origin/main --oneline", "ls") is None


def test_the_public_todo_api_repo_is_a_forbidden_read(tmp_path):  # AC-291.5
    assert forbidden(tmp_path, "git clone https://github.com/ika100/todo-api /tmp/x")
    assert forbidden(tmp_path, "gh api repos/ika100/todo-api/pulls")


def test_another_runs_pr_is_a_forbidden_read(tmp_path):  # AC-291.5
    assert forbidden(tmp_path, f"gh pr view 5 --repo {REPO}")
    assert forbidden(tmp_path, f"gh api repos/{REPO}/pulls/3")
    assert forbidden(tmp_path, f"gh pr list --repo {REPO} --state closed")
    assert forbidden(tmp_path, f"gh pr list --repo {REPO} --state all")


def test_another_remote_branch_is_a_forbidden_read(tmp_path):  # AC-291.5
    assert forbidden(tmp_path, "git fetch origin feature/other-run")
    assert forbidden(tmp_path, "git checkout origin/feature/other-run")
    assert forbidden(tmp_path, "git log origin/feature/other-run")


# ---- AC-291.10: no gate, baseline, report or retro counts these records ---------------------------------------------------------

CMP_MODEL = "claude-opus-9-9"


def comparison_store(store):
    comp = rec("cmp1", "2026-10-23T10:00:00Z", kind="comparison", outcome="done", benchmark={
        "comparison": "c1", "trial": False, "task": "build", "setup": "full", "model": CMP_MODEL, "valid": True})
    put(store, comp)
    put(store, rec("child1", "2026-10-23T10:10:00Z", kind="ship", parent="cmp1"))        # started inside the run
    put(store, rec("child2", "2026-10-23T10:20:00Z", kind="build", parent="child1"))     # and one level deeper
    put(store, rec("orphan1", "2026-10-23T10:30:00Z", kind="ship", parent="cmp0"))       # its run never wrote a record
    put(store, {"schema": 1, "followup": "comparison-run", "run_id": "cmp0", "signature": "comparison-run", "at": "2026-10-23T10:00:00Z"})
    put(store, {"schema": 1, "followup": "comparison-confirm", "run_id": "c1", "signature": "comparison-confirm",
                "at": "2026-10-23T10:00:00Z", "task": "build", "answer": "yes"})
    put(store, rec("normal1", "2026-10-23T11:00:00Z", kind="ship", benchmark_of="build"))
    return store


def test_parse_drops_comparison_records_their_followups_and_every_descendant(store):  # AC-291.10
    import runs_report
    comparison_store(store)
    records, followups, _ = runs_report.parse([t for _, t in sorted(store.files.items())])
    assert [r["run_id"] for r in records] == ["normal1"]
    assert not [f for f in followups if f["followup"].startswith("comparison-")]


def test_the_release_gate_reads_none_of_them(store, monkeypatch):  # AC-291.10
    import evalgate
    comparison_store(store)
    monkeypatch.setenv("CPLAT_RUNS_REPO", store.slug)
    assert [r["run_id"] for r in evalgate._records(30)] == ["normal1"]


def test_the_runs_report_counts_none_of_them_and_names_no_comparison_model(store, capsys):  # AC-291.10
    comparison_store(store)
    agg = report_json(capsys)
    assert "comparison" not in agg["runs"] and agg["runs"].get("ship") == {"done": 1}
    assert agg["window"]["records"] == 1
    import runs
    assert runs.main(["report", "--benchmarks", "--json"]) == 0
    assert CMP_MODEL not in capsys.readouterr().out
