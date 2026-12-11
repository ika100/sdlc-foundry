"""Spec 240 acceptance tests: the pre-freeze check runs the repo rules over the acceptance tests the build added (AC-240.1 to
AC-240.5, AC-240.7, AC-240.8) and the retro counts the findings (AC-240.6).

Seams: `red_rules` (new module, imported inside the tests), `promptpins.scan` / `changelogpins.scan` with a file list,
`cplat component build tests --red` and `build reviewed` on a fixture platform repo (shape from `.platform-settings.yml`, one
prompt, a base commit on `main`, a feature branch with the test commit), `cplat platform runs agent tester --rules-finding` and
`runs_report`. Contract: design.md sections 1 to 6. No test here pins prompt wording.
"""
import importlib
import json
import re
import subprocess
import time
from pathlib import Path

import pytest

import cplat
import runs
import runs_report
import spec
from test_160_lint_suppressions import g
from test_172_build_tests import PLAN, SPEC_ID, TASKS, commit
from test_runs_agents import agent, begin, end, entry  # noqa: F401
from test_runs_agents import repo as agent_repo  # noqa: F401  (fixture)
from test_runs import clock, mem, store  # noqa: F401  (fixtures)
from test_runs_report import rec
from test_runs_report_agents import agg, arec, ent, ev, row, TESTER
from test_spec import make

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "plugins" / "component" / "commands" / "build.md"
PHRASE = "quartz harbor lantern meadow"     # occurs only in the fixture's prompt
PROMPT = f"# demo\n\nAlways {PHRASE} before the freeze.\n"
RUNNABLE = {"shell": {"scripts": {"test-fast": "uv run pytest -q \"$@\""}}}

# no criterion tags: the red check then has no trace files, so only the rules decide the freeze
PIN = f'def test_pin():\n    assert "{PHRASE}" in doc()\n'                        # sentence-pin at line 2
SHORT = f'def test_short():\n    assert "{PHRASE}" in doc()  # interface: two words\n'    # short-interface at line 2
STRAY = "def test_stray():\n    value = 1  # interface: a reason with words\n    assert value\n"   # line 2
GLOB = ('from pathlib import Path\n\n\ndef test_glob():\n'
        '    assert list(Path("docs/changelog.d").glob("*.md"))\n')                                   # changelog-glob at line 5
CLEAN = "def test_clean():\n    assert 1 + 1 == 2\n"
ADDED = {"tests/cplat/test_added_glob.py": GLOB, "tests/cplat/test_added_pin.py": PIN,
         "tests/cplat/test_added_short.py": SHORT, "tests/cplat/test_added_stray.py": STRAY,
         "tests/cplat/test_added_clean.py": CLEAN}
SEEDED = [("changelog-glob", "tests/cplat/test_added_glob.py", 5), ("sentence-pin", "tests/cplat/test_added_pin.py", 2),
          ("short-interface", "tests/cplat/test_added_short.py", 2), ("stray-interface", "tests/cplat/test_added_stray.py", 2)]
OLD = "tests/cplat/test_old_pin.py"
SHORT_FIX = "give the `# interface:` reason 3 or more words"
STRAY_FIX = "remove the mark, because no literal on that line or the line below occurs in a prompt"


def rr():
    return importlib.import_module("red_rules")


def world(tmp_path, shape="platform", added=None):
    """A repo on `main` with a prompt, spec 007 `building`, a plan and one old test file with a sentence pin; then a feature
    branch with the commit of `added` test files."""
    root = tmp_path / "plat"
    root.mkdir(parents=True)
    g("init", "-q", "-b", "main", cwd=root)
    if shape == "platform":
        (root / ".platform-settings.yml").write_text("shape: platform\n")
    else:
        (root / ".copier-answers.yml").write_text(f"_src_path: gh:ika100/sdlc-foundry/templates/{shape}\nproject_name: app\n")
    make(root, status="building", plan=False)
    d = root / "docs" / "specs" / SPEC_ID
    (d / "plan.md").write_text(PLAN.format(hash=spec.read(d).ac_hash(), tasks=TASKS))
    (root / "devbox.json").write_text(json.dumps(RUNNABLE))
    for rel, text in {"plugins/demo/commands/demo.md": PROMPT, OLD: PIN}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    commit(root, "base")
    g("checkout", "-qb", f"feature/{SPEC_ID}", cwd=root)
    write(root, ADDED if added is None else added)
    commit(root, f"test(007): acceptance tests for {SPEC_ID}")
    return root


def write(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def cmd(capsys, root, *argv):
    capsys.readouterr()
    try:
        rc = cplat.main(["component", "build", *argv, "--repo", str(root)])
    except SystemExit as e:
        rc = e.code
    out = capsys.readouterr()
    return rc, out.out, out.err


def red(capsys, root, *extra):
    return cmd(capsys, root, "tests", SPEC_ID, "--red", *extra)


def rule_lines(out):
    return [ln for ln in out.splitlines() if ln.startswith("rules:")]


def key(text):
    m = re.match(r"rules: (\S+) (\S+):(\d+): ", text)
    assert m, text
    return m.group(1), m.group(2), int(m.group(3))


def subjects(root):
    return g("log", "--format=%s", cwd=root).splitlines()


# ---------------- AC-240.1: the four rules over the files the build changed ----------------

def test_the_scanners_take_an_optional_file_list_ac_240_1(tmp_path):  # AC-240.1
    import changelogpins
    import promptpins
    root = world(tmp_path)
    try:
        one = promptpins.scan(root, ["tests/cplat/test_added_pin.py"])
        other = changelogpins.scan(root, ["tests/cplat/test_added_pin.py"])
        globbed = changelogpins.scan(root, ["tests/cplat/test_added_glob.py"])
    except TypeError as e:
        raise AssertionError(f"a scanner takes no file list yet: {e}") from None
    assert {(k, f, ln) for k, f, ln, _, _ in one.failures} == {("sentence-pin", "tests/cplat/test_added_pin.py", 2)}
    assert other == []
    assert [(f, ln) for f, ln, _ in globbed] == [("tests/cplat/test_added_glob.py", 5)]
    every = {f for _, f, _, _, _ in promptpins.scan(root).failures}                       # no list: every test file, as before
    assert every == {OLD, "tests/cplat/test_added_pin.py", "tests/cplat/test_added_short.py", "tests/cplat/test_added_stray.py"}


def test_the_judged_set_is_what_the_build_added_or_changed_ac_240_1(tmp_path):  # AC-240.1
    root = world(tmp_path)
    assert rr().changed_tests(root) == sorted(ADDED)          # not the old test file, which is on main
    write(root, {OLD: PIN + "\n# changed\n"})
    commit(root, "touch the old file")
    assert OLD in rr().changed_tests(root)


def test_findings_name_the_rule_file_and_line_and_the_text_has_the_documented_form_ac_240_1(tmp_path):  # AC-240.1
    root = world(tmp_path)
    found = rr().findings(root)
    assert [(f.rule, f.file, f.line) for f in found] == sorted(SEEDED, key=lambda t: (t[1], t[2], t[0]))
    for f in found:
        assert f.text() == f"rules: {f.rule} {f.file}:{f.line}: {rr().FIXES[f.rule]}"
        assert f.name() == f"{f.rule} {f.file}:{f.line}"


def test_only_the_four_test_file_rules_run_and_nothing_from_the_prompts_ac_240_1(tmp_path, capsys):  # AC-240.1
    root = world(tmp_path)
    assert rr().RULES == ("sentence-pin", "short-interface", "stray-interface", "changelog-glob")
    assert {f.rule for f in rr().findings(root)} <= set(rr().RULES)
    rc, out, err = red(capsys, root)                           # the fixture has no rule register and an unlisted prompt
    assert rc == 0, err
    assert {ln.split(" ", 2)[1] for ln in rule_lines(out)} <= set(rr().RULES)
    assert all(ln.startswith(("rules:", "on escalation:", "none:", "cplat ")) or "test error" in ln for ln in out.splitlines()), out


def test_the_red_check_prints_the_rules_lines_before_its_command_ac_240_1(tmp_path, capsys):  # AC-240.1
    root = world(tmp_path)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    lines = out.splitlines()
    assert len(rule_lines(out)) == 4 and lines[-1] != "" and not lines[-1].startswith(("rules:", "on escalation:"))
    assert lines.index(rule_lines(out)[-1]) < len(lines) - 1
    doc = json.loads(red(capsys, root, "--json")[1])
    assert doc["rules"] == rule_lines(out) and isinstance(doc["rules_escalation"], str)


# ---------------- AC-240.2: the fixture repo ----------------

def test_four_seeded_problems_give_exactly_four_finding_lines_ac_240_2(tmp_path, capsys):  # AC-240.2
    root = world(tmp_path)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    lines = rule_lines(out)
    assert len(lines) == 4, lines
    assert sorted(key(ln) for ln in lines) == sorted(SEEDED)
    assert "test_added_clean.py" not in out and "test_old_pin.py" not in out


def test_the_unchanged_and_the_clean_file_report_nothing_ac_240_2(tmp_path):  # AC-240.2
    root = world(tmp_path)
    files = {f.file for f in rr().findings(root)}
    assert "tests/cplat/test_added_clean.py" not in files and OLD not in files
    assert rr().findings(world(tmp_path / "second", added={"tests/cplat/test_added_clean.py": CLEAN})) == []


def test_an_explicit_file_list_judges_only_those_files_ac_240_2(tmp_path):  # AC-240.2
    root = world(tmp_path)
    got = rr().findings(root, ["tests/cplat/test_added_stray.py", "tests/cplat/missing_file.py", "docs/notes.md"])
    assert [(f.rule, f.file) for f in got] == [("stray-interface", "tests/cplat/test_added_stray.py")]


# ---------------- AC-240.3: with the red lines, before the freeze ----------------

def test_the_findings_come_in_the_one_message_of_the_red_check_ac_240_3(tmp_path, capsys):  # AC-240.3
    root = world(tmp_path)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    lines = out.splitlines()
    firsts = [i for i, ln in enumerate(lines) if ln.startswith("rules:")]
    escs = [i for i, ln in enumerate(lines) if ln.startswith("on escalation:")]
    assert firsts and len(escs) == 1, out
    first, esc = firsts[0], escs[0]
    assert first < esc < len(lines) - 1                     # rules lines, the escalation line, then the command or none
    assert all(ln.startswith("rules:") for ln in lines[first:esc])
    for ln in rule_lines(out):
        assert ln.rsplit(": ", 1)[-1] and key(ln)             # rule, file:line and a fix


def test_the_freeze_is_refused_while_a_finding_remains_ac_240_3(tmp_path, capsys):  # AC-240.3
    root = world(tmp_path)
    before = subjects(root)
    rc, out, err = cmd(capsys, root, "reviewed", SPEC_ID)
    assert rc == 1
    for rule, file, line in SEEDED:
        assert f"rules: {rule} {file}:{line}: " in err
    assert subjects(root) == before and not any("reviewed acceptance" in s for s in subjects(root))


def test_the_tests_freeze_once_the_findings_are_fixed_ac_240_3(tmp_path, capsys):  # AC-240.3
    root = world(tmp_path)
    assert cmd(capsys, root, "reviewed", SPEC_ID)[0] == 1
    write(root, {rel: CLEAN for rel in ADDED})
    commit(root, "fix the rules findings")
    rc, out, err = red(capsys, root)
    assert rc == 0 and rule_lines(out) == [] and "on escalation:" not in out
    rc, out, err = cmd(capsys, root, "reviewed", SPEC_ID)
    assert rc == 0, err
    assert subjects(root)[0] == f"test(007): reviewed acceptance tests for {SPEC_ID}"


def test_a_fixed_finding_leaves_the_others_in_the_next_round_ac_240_3(tmp_path, capsys):  # AC-240.3
    root = world(tmp_path)
    write(root, {"tests/cplat/test_added_glob.py": CLEAN, "tests/cplat/test_added_pin.py": CLEAN})
    commit(root, "tester round 1")
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    assert sorted(key(ln)[0] for ln in rule_lines(out)) == ["short-interface", "stray-interface"]
    assert cmd(capsys, root, "reviewed", SPEC_ID)[0] == 1


def test_build_phase_1_sends_the_rules_lines_and_records_them_ac_240_3():  # AC-240.3
    text = BUILD.read_text().split("## Phase 1")[1].split("\n## Phase ")[0]
    lines = text.splitlines()
    checks = [ln for ln in lines if re.search(r"build tests\s+<id>\s+--red", ln)]      # the bullet of the red check
    calls = [ln for ln in lines if "runs agent tester" in ln]                          # the one metrics call
    assert len(checks) == 1 and len(calls) == 1, (checks, calls)
    assert re.search(r"`rules:`|rules: lines|`rules:", checks[0]), "the red-check bullet does not send the rules lines back"
    assert "on escalation" in checks[0] and re.search(r"\b2 rounds\b", checks[0])      # the same rounds and escalation as the red lines
    assert re.search(r"--rules-finding\s+'<rule> <file>:<line>'", calls[0])
    assert "--untraced" in calls[0] and "--wrong-failure" in calls[0]                    # one call, not a second one


# ---------------- AC-240.4: escalate before the freeze ----------------

def test_the_escalation_line_names_each_finding_ac_240_4(tmp_path):  # AC-240.4
    root = world(tmp_path)
    found = rr().findings(root)
    names = "; ".join(f.name() for f in found)
    assert rr().escalation_line(found) == f"on escalation: rules findings after 2 tester rounds: {names}"
    assert rr().escalation_line([]) is None


def test_the_red_check_prints_the_escalation_line_for_the_build_ac_240_4(tmp_path, capsys):  # AC-240.4
    root = world(tmp_path)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    escs = [ln for ln in out.splitlines() if ln.startswith("on escalation:")]
    assert len(escs) == 1, out
    esc = escs[0]
    for rule, file, line in SEEDED:
        assert f"{rule} {file}:{line}" in esc
    assert esc == rr().escalation_line(rr().findings(root))


def test_no_reviewed_commit_is_made_with_a_remaining_finding_ac_240_4(tmp_path, capsys):  # AC-240.4
    root = world(tmp_path)
    for _ in range(3):                                         # whatever the number of rounds, the gate holds
        rc, out, err = cmd(capsys, root, "reviewed", SPEC_ID)
        assert rc == 1
    assert not any("reviewed acceptance" in s for s in subjects(root))


# ---------------- AC-240.5: bounded, no test process ----------------

def test_twenty_files_finish_within_ten_seconds_and_start_no_test_process_ac_240_5(tmp_path, monkeypatch):  # AC-240.5
    bulk = {f"tests/cplat/test_bulk_{i:02d}.py": (CLEAN if i % 4 else STRAY) for i in range(20)}
    root = world(tmp_path, added=bulk)
    started = []
    real = subprocess.Popen

    class Spy(real):
        def __init__(self, args, *a, **kw):
            started.append(list(args) if not isinstance(args, str) else [args])
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", Spy)
    t0 = time.monotonic()
    found = rr().findings(root)
    assert time.monotonic() - t0 < 10
    assert len(found) == 5 and {f.rule for f in found} == {"stray-interface"}
    assert started and all(Path(a[0]).name == "git" for a in started), started


# ---------------- AC-240.6: counted for the retro ----------------

def test_each_rules_finding_is_one_tester_event_ac_240_6(agent_repo, store):  # AC-240.6
    begin(agent_repo)
    assert agent(agent_repo, "tester", "--rules-finding", "stray-interface tests/cplat/test_x.py:4",
                 "--rules-finding", "sentence-pin tests/cplat/test_y.py:9") == 0
    t = entry(end(agent_repo, store), "svc-go:tester")
    got = [e for e in t["events"] if e["reason"] == "rules finding"]
    assert sorted((e["rule"], e["file"], e["line"]) for e in got) == [
        ("sentence-pin", "tests/cplat/test_y.py", 9), ("stray-interface", "tests/cplat/test_x.py", 4)]
    assert all(e["kind"] == "tester" and e["criterion"] is None and e["test"] is None for e in got)
    assert t["counts"]["tester_events"].get("rules finding") == 2


def test_a_malformed_rules_finding_is_no_event_and_never_fails_ac_240_6(agent_repo, store):  # AC-240.6
    begin(agent_repo)
    for bad in ("nonsense tests/cplat/test_x.py:4", "stray-interface tests/cplat/test_x.py", "stray-interface"):
        assert agent(agent_repo, "tester", "--rules-finding", bad) == 0
    t = entry(end(agent_repo, store), "svc-go:tester")
    assert [e for e in t["events"] if e["reason"] == "rules finding"] == []


def test_the_report_counts_the_events_and_lists_the_cause_ac_240_6():  # AC-240.6
    evs = [ev("tester", 1, reason="rules finding", rule="stray-interface", file="tests/cplat/test_x.py", line=4, criterion=None, test=None),
           ev("tester", 2, reason="rules finding", rule="stray-interface", file="tests/cplat/test_z.py", line=2, criterion=None, test=None),
           ev("tester", 3, reason="untraced", criterion="AC-1.1", test=None)]
    a = agg([arec("t1", "2026-10-20T10:00:00Z", [ent(TESTER, evs)])])
    r = row(a, "svc:tester")
    assert r["metrics"]["tester_events"]["avg"] == 3.0
    assert set(r["metrics"]["tester_events"]["by_reason"]) == {"untraced", "wrong failure"}
    assert {"cause": "rules finding stray-interface", "count": 2, "run_id": "t1"} in r["top_causes"]


# ---------------- AC-240.7: the fixes ----------------

def test_each_rule_has_its_fix_text_ac_240_7():  # AC-240.7
    import changelogpins
    import promptpins
    assert rr().FIXES == {"sentence-pin": promptpins.PIN_MESSAGE, "short-interface": SHORT_FIX,
                          "stray-interface": STRAY_FIX, "changelog-glob": changelogpins.MESSAGE}
    assert "changelog_entry" in rr().FIXES["changelog-glob"] and "# interface:" in rr().FIXES["sentence-pin"]


def test_the_printed_lines_carry_the_fix_of_their_rule_ac_240_7(tmp_path, capsys):  # AC-240.7
    import changelogpins
    import promptpins
    root = world(tmp_path)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    fixes = {key(ln)[0]: ln.split(f":{key(ln)[2]}: ", 1)[1] for ln in rule_lines(out)}
    assert fixes == {"sentence-pin": promptpins.PIN_MESSAGE, "short-interface": SHORT_FIX,
                     "stray-interface": STRAY_FIX, "changelog-glob": changelogpins.MESSAGE}


# ---------------- AC-240.8: other shapes (guard) ----------------

@pytest.mark.parametrize("shape", ["service-python", "library-python"])
def test_another_shape_prints_no_rules_line_and_freezes_as_before_ac_240_8(tmp_path, capsys, shape):  # AC-240.8
    root = world(tmp_path, shape=shape)
    rc, out, err = red(capsys, root)
    assert rc == 0, err
    assert "rules:" not in out and "on escalation: rules" not in out
    doc = json.loads(red(capsys, root, "--json")[1])
    assert doc.get("rules", []) == [] and doc.get("rules_escalation") is None
    rc, out, err = cmd(capsys, root, "reviewed", SPEC_ID)
    assert rc == 0, err
    assert subjects(root)[0] == f"test(007): reviewed acceptance tests for {SPEC_ID}"
