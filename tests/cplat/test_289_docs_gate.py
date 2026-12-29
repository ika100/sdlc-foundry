"""Spec 289 acceptance tests: the docs gate (AC-289.1 to AC-289.5).

A feat or breaking PR that changes platform code changes a reader page or carries `Docs: none, <reason>`. One rule in
`pr_rules` gives the verdict for CI (`scripts/check-docs-required.py`), `cplat platform pr-check`, `cplat pr open` and
`cplat component ship pr`.

Seams: the pure functions of `pr_rules`; a real git repo under tmp_path shaped like the platform repo (with a
`site/scripts/sync-docs.mjs` that lists `docs/guide.md` as the one reader page besides README.md); the CI script as a
subprocess with its environment; the fake git and gh of the spec 126 tests for `pr open` and `ship pr`.
"""
import json
import os
import subprocess
import sys

import pytest
import yaml

import core
import house_rules
import pr as prmod
import pr_rules
import ship
from changelog_support import changelog_entry
from test_pr_open import Fake, URL, allow, env  # noqa: F401  (fixtures, helpers)
from test_ship import git, repo as ship_repo  # noqa: F401  (fixtures, helpers)
from test_ship_pr_126 import Gh, Fake2, BODY, BRANCH, PR_URL, TITLE as SHIP_TITLE  # noqa: F401  (fixtures, helpers)

ROOT = core.PLATFORM_ROOT
CI_SCRIPT = ROOT / "scripts" / "check-docs-required.py"
SYNC = "export const pages = [\n  { src: 'docs/guide.md' },\n  { src: 'docs/AGENTS.md' },\n]\n"
FEAT = "feat(cplat): a change"
READERS = {"README.md", "docs/guide.md"}
REASON_LINE = "Docs: none, an internal refactor of the runner"


def rule():
    """The docs rule of pr_rules; a missing function is a failed assertion, not an import error of the test."""
    fn = getattr(pr_rules, "docs_error", None)
    assert fn is not None, "pr_rules.docs_error does not exist yet (spec 289)"
    return fn


def verdict(title=FEAT, body="", files=("scripts/x.py",), added=(), readers=frozenset(READERS)):
    return rule()(title, body, list(files), list(added), set(readers))


# ---------------- AC-289.1: an in-scope PR without a reader page and docs line is an error ----------------

def test_a_feat_without_reader_page_or_docs_line_is_one_docs_error_ac_289_1():  # AC-289.1
    msg = verdict()
    assert msg is not None and "\n" not in msg
    assert msg.startswith("docs: this feat PR changes 1 platform file(s) (scripts/x.py) but no reader page:")
    assert "change a reader page" in msg and "Docs: none, <reason>" in msg       # both ways out


def test_the_message_names_the_first_three_code_paths_ac_289_1():  # AC-289.1
    msg = verdict(files=["scripts/a.py", "plugins/b.md", "templates/c.yml", "scripts/d.py", "docs/specs/x.md"])
    assert msg is not None and "changes 4 platform file(s) (scripts/a.py, plugins/b.md, templates/c.yml …)" in msg


def test_a_bang_title_is_breaking_ac_289_1():  # AC-289.1
    msg = verdict(title="fix(x)!: change the flag")
    assert msg is not None and msg.startswith("docs: this breaking PR changes 1 platform file(s)")


def test_feat_wins_over_breaking_in_the_message_ac_289_1():  # AC-289.1
    msg = verdict(title="feat(x)!: change the flag")
    assert msg is not None and msg.startswith("docs: this feat PR")


def test_a_fix_with_an_added_breaking_fragment_is_in_scope_ac_289_1():  # AC-289.1
    files = ["scripts/x.py", "docs/changelog.d/289-x.breaking.md"]
    msg = verdict(title="fix(x): a change", files=files, added=["docs/changelog.d/289-x.breaking.md"])
    assert msg is not None and msg.startswith("docs: this breaking PR")


def test_a_changed_breaking_fragment_that_is_not_added_does_not_count_ac_289_1():  # AC-289.1
    files = ["scripts/x.py", "docs/changelog.d/289-x.breaking.md"]
    assert verdict(title="fix(x): a change", files=files, added=[]) is None


@pytest.mark.parametrize("only", [
    "docs/changelog.d/289-x.added.md", "docs/specs/289-x/spec.md", "docs/adr/074-x.md",
    "docs/AGENTS.md", "site/src/content/docs/reference/x.md",
])
def test_pages_that_are_not_reader_pages_do_not_satisfy_the_gate_ac_289_1(only):  # AC-289.1
    assert verdict(files=["scripts/x.py", only]) is not None


def test_a_deleted_reader_page_does_not_satisfy_the_gate_ac_289_1():  # AC-289.1
    # reader_paths reads the checked-out tree, so a page the PR deletes is absent from `readers`
    assert verdict(files=["scripts/x.py", "docs/gone.md"], readers={"README.md", "docs/guide.md"}) is not None


@pytest.mark.parametrize("title, fragment", [
    (FEAT, "289-a.added.md"),
    ("fix(x)!: a change", "289-a.changed.md"),
    ("fix(x): a change", "289-a.breaking.md"),
])
def test_the_cli_text_output_is_one_error_docs_line_and_exits_1_ac_289_1(tmp_path, capsys, title, fragment):  # AC-289.1
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    commit(r, f"docs/changelog.d/{fragment}", "**A change (spec 289).** Text.\n")
    rc = house_rules.main(["--repo", str(r), "--base", "main", "--title", title])
    out = capsys.readouterr().out.splitlines()
    errors = [ln for ln in out if ln.startswith("ERROR:")]
    assert rc == 1 and len(errors) == 1 and errors[0].startswith("ERROR: docs:")
    assert "change a reader page" in errors[0] and "Docs: none, <reason>" in errors[0]


@pytest.mark.parametrize("title, fragment", [
    (FEAT, "289-a.added.md"),
    ("fix(x)!: a change", "289-a.changed.md"),
    ("fix(x): a change", "289-a.breaking.md"),
])
def test_pr_check_reports_the_docs_error_for_every_way_in_scope_ac_289_1(tmp_path, title, fragment):  # AC-289.1
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    commit(r, f"docs/changelog.d/{fragment}", "**A change (spec 289).** Text.\n")
    problems = [p for p in check(r, title=title)[1] if p.startswith("docs:")]
    assert len(problems) == 1 and "Docs: none, <reason>" in problems[0]


# ---------------- AC-289.2: a reader page or a valid docs line passes ----------------

@pytest.mark.parametrize("page", ["docs/guide.md", "README.md"])
def test_a_changed_reader_page_passes_ac_289_2(page):  # AC-289.2
    assert verdict(files=["scripts/x.py", page]) is None


def test_an_added_reader_page_passes_ac_289_2():  # AC-289.2
    assert verdict(files=["scripts/x.py", "docs/guide.md"], added=["docs/guide.md"]) is None


@pytest.mark.parametrize("body", [
    REASON_LINE + "\n",
    "## Summary\n\nText\n\n" + REASON_LINE,
    "DOCS: NONE, internal only\n",
    "   docs: none,   spaced reason   \n",
    "<!-- note -->\nDocs: none, real reason\n",
])
def test_a_docs_line_with_a_reason_passes_ac_289_2(body):  # AC-289.2
    assert verdict(body=body) is None
    assert pr_rules.docs_reason(body)


@pytest.mark.parametrize("body", [
    "Docs: none,\n",
    "Docs: none,    \n",
    "Docs: none, <reason>\n",
    "<!-- Docs: none, hidden reason -->\n",
    "<!--\nDocs: none, hidden reason\n-->\n",
    "text <!-- start\nDocs: none, hidden in an unclosed comment\n",
    "Docs: none\n",
    "We say Docs: none, in a sentence\n",
])
def test_a_docs_line_that_does_not_count_keeps_the_error_ac_289_2(body):  # AC-289.2
    msg = verdict(body=body)
    assert msg is not None and msg.startswith("docs: this feat PR")


def test_a_valid_line_outside_a_comment_still_counts_next_to_a_hidden_one_ac_289_2():  # AC-289.2
    assert verdict(body="<!-- Docs: none, <reason> -->\nDocs: none, shown\n") is None


def test_pr_check_passes_with_a_reader_page_or_a_docs_line_ac_289_2(tmp_path):  # AC-289.2
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    assert [p for p in check(r)[1] if p.startswith("docs:")]          # the sentinel: without either, the rule reports
    assert [p for p in check(r, body=REASON_LINE)[1] if p.startswith("docs:")] == []
    commit(r, "docs/guide.md", "changed\n")
    assert [p for p in check(r)[1] if p.startswith("docs:")] == []


def test_no_label_skips_the_gate_ac_289_2():  # AC-289.2
    # the `no-spec` label is the spec rule's way out; the docs rule has no label and its function takes none
    assert verdict() is not None
    import inspect
    assert "labels" not in inspect.signature(rule()).parameters


def test_pr_check_ignores_the_no_spec_label_for_the_docs_rule_ac_289_2(tmp_path):  # AC-289.2
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    commit(r, "docs/changelog.d/289-a.added.md", "**A change (spec 289).** Text.\n")
    problems = house_rules.check(r, title=FEAT, body="", labels=["no-spec"], base="main", fix=False, rules=house_rules.RULES)[1]
    assert len([p for p in problems if p.startswith("docs:")]) == 1


# ---------------- AC-289.3: not in scope, nothing is reported ----------------

@pytest.mark.parametrize("title", [
    "fix(x): a change", "chore: a change", "refactor(x): a change", "perf: a change", "test: a change",
    "ci: a change", "build: a change", "style: a change", "docs: a change",
    "revert: feat(x): a change", "revert(x)!: a change", "revert!: a change",
])
@pytest.mark.parametrize("body", ["", REASON_LINE, "Docs: none,\n"])
def test_a_pr_that_is_not_in_scope_reports_nothing_ac_289_3(title, body):  # AC-289.3
    assert rule()("feat(x): sentinel so that a missing rule fails here", "", ["scripts/x.py"], [], set(READERS)) is not None
    assert verdict(title=title, body=body) is None


@pytest.mark.parametrize("title", [FEAT, "fix(x)!: a change"])
def test_a_pr_that_changes_no_platform_code_reports_nothing_ac_289_3(title):  # AC-289.3
    assert rule()("feat(x): sentinel", "", ["scripts/x.py"], [], set(READERS)) is not None
    assert verdict(title=title, files=["docs/specs/289-x/spec.md", "docs/changelog.d/289-x.added.md", "tests/cplat/test_x.py"]) is None


def test_a_title_the_rule_cannot_split_is_not_in_scope_ac_289_3():  # AC-289.3
    assert rule()("feat(x): sentinel", "", ["scripts/x.py"], [], set(READERS)) is not None
    assert verdict(title="Price alerts") is None


def test_without_a_reader_page_list_the_library_rule_reports_nothing_ac_289_3():  # AC-289.3
    assert rule()("feat(x): sentinel", "", ["scripts/x.py"], [], set(READERS)) is not None
    assert rule()(FEAT, "", ["scripts/x.py"], [], None) is None


def test_pr_check_reports_no_docs_error_for_a_spec_only_feat_ac_289_3(tmp_path):  # AC-289.3
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    assert [p for p in check(r)[1] if p.startswith("docs:")]          # the sentinel: the rule runs at all
    r2 = platform_repo(tmp_path / "second")
    commit(r2, "docs/specs/289-x/spec.md")
    assert [p for p in check(r2)[1] if p.startswith("docs:")] == []


# ---------------- reader_paths and with_docs_line (the contract's functions) ----------------

def test_reader_paths_is_none_without_the_sync_config_and_a_posix_set_with_it_ac_289_3(tmp_path):  # AC-289.3
    fn = getattr(pr_rules, "reader_paths", None)
    assert fn is not None, "pr_rules.reader_paths does not exist yet (spec 289)"
    bare = tmp_path / "bare"
    bare.mkdir()
    assert fn(bare) is None
    r = platform_repo(tmp_path / "p")
    assert fn(r) == READERS


# ---------------- AC-289.4: CI and pr-check give one verdict; a corrected description turns it green ----------------

def ci(repo, title, body, base, head):
    assert CI_SCRIPT.is_file(), "scripts/check-docs-required.py does not exist yet (spec 289)"
    e = {**os.environ, "PR_TITLE": title, "PR_BODY": body, "BASE_SHA": base, "HEAD_SHA": head}
    return subprocess.run([sys.executable, str(CI_SCRIPT)], cwd=repo, env=e, capture_output=True, text=True, timeout=120)


def shas(repo):
    return git(repo, "rev-parse", "main"), git(repo, "rev-parse", "HEAD")


def test_ci_and_pr_check_give_the_same_line_ac_289_4(tmp_path):  # AC-289.4
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    base, head = shas(r)
    p = ci(r, FEAT, "", base, head)
    [local] = [x for x in check(r)[1] if x.startswith("docs:")]
    assert p.returncode == 1 and p.stdout.strip() == f"ERROR: {local}"


@pytest.mark.parametrize("title, body, extra", [
    (FEAT, REASON_LINE, ()),
    (FEAT, "", ("docs/guide.md",)),
    ("fix(x): a change", "", ()),
    ("fix(x)!: a change", "Docs: none, <reason>", ()),
])
def test_ci_and_pr_check_agree_on_every_input_ac_289_4(tmp_path, title, body, extra):  # AC-289.4
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    for f in extra:
        commit(r, f, "changed\n")
    base, head = shas(r)
    p = ci(r, title, body, base, head)
    local = [x for x in check(r, title=title, body=body)[1] if x.startswith("docs:")]
    assert (p.returncode == 1) == bool(local)
    assert p.stdout.strip() == (f"ERROR: {local[0]}" if local else "OK: docs rule satisfied")


def test_ci_judges_an_edited_description_without_a_new_commit_ac_289_4(tmp_path):  # AC-289.4
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    base, head = shas(r)
    red = ci(r, FEAT, "## Summary\n", base, head)
    green = ci(r, FEAT, "## Summary\n\n" + REASON_LINE + "\n", base, head)
    assert red.returncode == 1 and green.returncode == 0 and git(r, "rev-parse", "HEAD") == head


def test_the_ci_script_fails_when_the_reader_page_list_is_missing_ac_289_4(tmp_path):  # AC-289.4
    r = platform_repo(tmp_path)
    (r / "site/scripts/sync-docs.mjs").unlink()
    git(r, "add", "-A")
    git(r, "commit", "-q", "-s", "-m", "no sync")
    commit(r, "scripts/x.py")
    base, head = shas(r)
    p = ci(r, "chore: a change", "", base, head)           # even a PR that is not in scope: the gate cannot run, so it fails
    assert p.returncode == 1 and p.stdout.startswith("ERROR: docs: ") and "site/scripts/sync-docs.mjs" in p.stdout


def test_the_ci_script_runs_with_the_standard_library_only_ac_289_4(tmp_path):  # AC-289.4
    r = platform_repo(tmp_path)
    commit(r, "scripts/x.py")
    base, head = shas(r)
    assert CI_SCRIPT.is_file(), "scripts/check-docs-required.py does not exist yet (spec 289)"
    e = {**os.environ, "PR_TITLE": FEAT, "PR_BODY": "", "BASE_SHA": base, "HEAD_SHA": head}
    p = subprocess.run([sys.executable, "-I", "-S", str(CI_SCRIPT)], cwd=r, env=e, capture_output=True, text=True, timeout=120)
    assert p.returncode == 1 and p.stdout.startswith("ERROR: docs: "), p.stderr


def workflow():
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())


def test_ci_has_the_docs_required_job_that_a_description_edit_reruns_ac_289_4():  # AC-289.4
    job = workflow()["jobs"].get("docs-required")
    assert job is not None, "ci.yml has no job docs-required"
    assert "check-docs-required.py" in json.dumps(job["steps"])
    cond = str(job.get("if", ""))
    assert "pull_request" in cond and "action" not in cond and "edited" not in cond   # runs on every pull_request event, edited included
    assert "edited" in json.dumps(workflow()[True]["pull_request"]["types"])           # the trigger (YAML reads `on` as True)
    assert any(s.get("with", {}).get("fetch-depth") == 0 for s in job["steps"])


def test_a_red_docs_job_makes_ci_success_red_and_a_meta_run_rechecks_it_ac_289_4():  # AC-289.4
    jobs = workflow()["jobs"]
    assert "docs-required" in jobs["ci-success"]["needs"]
    owned = [s["env"]["OWN_JOBS"] for s in jobs["ci-success"]["steps"] if "OWN_JOBS" in s.get("env", {})]
    assert owned and "docs-required" in owned[0].split(",")
    assert jobs["ci-success"].get("if") == "always()"           # a skipped or failed needed job still reaches the verdict
    job = jobs["docs-required"]
    assert job.get("permissions") == {"contents": "read"}
    assert any(str(s.get("run", "")).strip() == "python3 scripts/check-docs-required.py" for s in job["steps"])


# ---------------- AC-289.5: pr open and ship pr refuse before anything is pushed ----------------

def test_with_docs_line_appends_one_line_and_is_idempotent_ac_289_5():  # AC-289.5
    fn = getattr(pr_rules, "with_docs_line", None)
    assert fn is not None, "pr_rules.with_docs_line does not exist yet (spec 289)"
    once = fn("## Summary\n\nText\n", "an  internal\nrefactor")
    assert once == "## Summary\n\nText\n\nDocs: none, an internal refactor\n"
    assert fn(once, "another reason") == once
    assert fn("Docs: none, kept\n", "other") == "Docs: none, kept\n"


@pytest.mark.parametrize("reason", ["", "   ", "<reason>"])
def test_with_docs_line_refuses_an_empty_or_placeholder_reason_ac_289_5(reason):  # AC-289.5
    fn = getattr(pr_rules, "with_docs_line", None)
    assert fn is not None, "pr_rules.with_docs_line does not exist yet (spec 289)"
    with pytest.raises(ValueError, match="--docs-none needs a reason"):
        fn("body\n", reason)


@pytest.fixture()
def pro_docs(tmp_path, monkeypatch):
    """The `pr open` world of spec 126: platform repo, fake git and gh, plus a reader-page list and a spec in the diff."""
    import pr_open
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "PR_BODY.md").write_text("## Related issues\n\n{{CLOSES}}\n")  # interface: the body template cplat fills, as in spec 126
    (tmp_path / ".platform-settings.yml").write_text("shape: platform\n")
    (tmp_path / "site" / "scripts").mkdir(parents=True)
    (tmp_path / "site" / "scripts" / "sync-docs.mjs").write_text(SYNC)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n")
    (tmp_path / "README.md").write_text("# Readme\n")
    fake = Fake2(tmp_path)
    fake.open_issues = {"5"}
    fake.diff_files, fake.porcelain = ["scripts/x.py", "docs/specs/289-x/spec.md"], []
    monkeypatch.setattr(pr_open, "run", fake)
    allow(tmp_path, ["Bash(gh pr create *)"])
    return fake


def open_cmd(fake, capsys, *extra, title="feat(api): add the thing"):
    code = prmod.main(["open", "--title", title, "--issues", "#5", "--repo", str(fake.repo), *extra])
    cap = capsys.readouterr()
    return code, cap.out + cap.err


def nothing_pushed(fake):
    assert not fake.has("add") and not fake.has("commit") and not fake.has("push") and not fake.has("gh", "pr", "create")


def test_pr_open_refuses_before_anything_changes_ac_289_5(pro_docs, capsys, monkeypatch):  # AC-289.5
    import builtins

    def no_question(*a, **k):
        raise AssertionError("the refusal asked a question")

    class NoStdin:
        def read(self, *a):
            no_question()
        readline = readlines = read

    monkeypatch.setattr(builtins, "input", no_question)
    monkeypatch.setattr(sys, "stdin", NoStdin())
    code, out = open_cmd(pro_docs, capsys)
    assert code == 2
    assert not [c for c in pro_docs.calls if any("escalat" in str(a) for a in c)]       # no escalation recorded
    assert "ERROR: docs: this feat PR changes 1 platform file(s) (scripts/x.py) but no reader page:" in out
    assert "--docs-none" in out and "Docs: none, <reason>" in out
    nothing_pushed(pro_docs)


def test_pr_open_with_docs_none_holds_the_line_exactly_once_ac_289_5(pro_docs, capsys):  # AC-289.5
    code, out = open_cmd(pro_docs, capsys, "--docs-none", "an internal change of the runner")
    assert code == 0, out
    create = pro_docs.has("gh", "pr", "create")[0]
    body = (pro_docs.repo / create[create.index("--body-file") + 1]).read_text()
    assert body.count("Docs: none, an internal change of the runner") == 1


@pytest.mark.parametrize("reason", ["", "<reason>"])
def test_pr_open_refuses_an_empty_or_placeholder_reason_ac_289_5(pro_docs, capsys, reason):  # AC-289.5
    code, out = open_cmd(pro_docs, capsys, "--docs-none", reason)
    assert code == 2 and "--docs-none needs a reason" in out
    nothing_pushed(pro_docs)


def test_pr_open_passes_when_the_branch_changes_a_reader_page_ac_289_5(pro_docs, capsys):  # AC-289.5
    assert open_cmd(pro_docs, capsys)[0] == 2                          # the sentinel: without the page it is refused
    pro_docs.calls.clear()
    pro_docs.diff_files = ["scripts/x.py", "docs/specs/289-x/spec.md", "docs/guide.md"]
    code, out = open_cmd(pro_docs, capsys)
    assert code == 0 and "docs:" not in out


def test_pr_open_counts_an_uncommitted_reader_page_ac_289_5(pro_docs, capsys):  # AC-289.5
    assert open_cmd(pro_docs, capsys)[0] == 2                          # the sentinel: without the page it is refused
    pro_docs.calls.clear()
    pro_docs.porcelain = ["docs/guide.md"]
    code, out = open_cmd(pro_docs, capsys)
    assert code == 0 and "docs:" not in out


def test_pr_open_ignores_the_no_spec_label_for_the_docs_rule_ac_289_5(pro_docs, capsys):  # AC-289.5
    code, out = open_cmd(pro_docs, capsys, "--no-spec")
    assert code == 2 and "ERROR: docs:" in out


def test_pr_open_outside_the_platform_repo_ignores_docs_none_with_a_note_ac_289_5(pro_docs, capsys):  # AC-289.5
    (pro_docs.repo / ".platform-settings.yml").unlink()    # a component repo declares no shape
    code, out = open_cmd(pro_docs, capsys, "--docs-none", "internal")
    assert "note: --docs-none ignored, only the platform repo has the docs rule" in out


@pytest.fixture()
def dworld(ship_repo, monkeypatch):
    """The `ship pr` world of spec 126 (platform repo on its feature branch, phase pr) with a reader-page list committed."""
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    (ship_repo / ".copier-answers.yml").unlink()
    (ship_repo / ".platform-settings.yml").write_text("shape: platform\n")
    (ship_repo / "devbox.json").write_text(json.dumps({"shell": {"scripts": {"ci": "true"}}}))
    (ship_repo / "site" / "scripts").mkdir(parents=True)
    (ship_repo / "site" / "scripts" / "sync-docs.mjs").write_text(SYNC)
    (ship_repo / "docs").mkdir(exist_ok=True)
    (ship_repo / "docs" / "guide.md").write_text("# Guide\n")
    git(ship_repo, "add", "-A")
    git(ship_repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "platform")
    ship.start(ship_repo, "7", True)
    git(ship_repo, "checkout", "-q", "-b", BRANCH)
    ship.set_phase(ship_repo, "pr")
    gh, events, real = Gh(), [], ship.run

    def fake_run(cmd, **kw):
        if cmd[:3] == ["devbox", "run", "ci"]:
            events.append(("ci", kw.get("env") or {}))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[:2] == ["git", "push"]:
            events.append(("push",))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return real(cmd, **kw)
    monkeypatch.setattr(ship, "gh", gh)
    monkeypatch.setattr(ship, "run", fake_run)
    w = type("W", (), {})()
    w.repo, w.gh, w.events, w.body = ship_repo, gh, events, ship_repo / ".pr-body.md"
    w.body.write_text(BODY)

    def change(*files):
        for f in files:
            (ship_repo / f).parent.mkdir(parents=True, exist_ok=True)
            (ship_repo / f).write_text(f)
        git(ship_repo, "add", "-A")
        git(ship_repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "work")

    def pr(*extra, title=SHIP_TITLE):
        return ship.main(["--repo", str(ship_repo), "pr", "--title", title, "--body-file", str(w.body), *extra])
    w.change, w.pr = change, pr
    return w


def test_ship_pr_refuses_with_exit_2_before_ci_and_push_and_escalates_nothing_ac_289_5(dworld):  # AC-289.5
    dworld.change("scripts/x.py", "docs/specs/289-x/spec.md")
    with pytest.raises(core.PlatformError) as e:
        dworld.pr()
    assert type(e.value).__name__ == "DocsRefused" and e.value.exit_code == 2
    assert str(e.value).startswith("docs: this feat PR changes 1 platform file(s) (scripts/x.py) but no reader page:")
    assert "Docs: none, <reason>" in str(e.value)
    assert '--docs-none "' in (e.value.hint or "")                      # the option that supplies the reason is in the hint
    assert not [x for x in dworld.events if x[0] in ("ci", "push")]
    assert not dworld.gh.has("pr", "create") and not dworld.gh.has("pr", "edit")
    st = ship.load_state(dworld.repo)
    assert st["phase"] == "pr" and not st.get("pr") and not st.get("escalation")


def test_ship_pr_with_docs_none_opens_a_pr_with_the_line_once_ac_289_5(dworld):  # AC-289.5
    dworld.change("scripts/x.py", "docs/specs/289-x/spec.md")
    assert dworld.pr("--docs-none", "an internal change of the runner") == 0
    assert [x for x in dworld.events if x[0] == "ci"][-1][1]["PR_BODY"].count("Docs: none, an internal change of the runner") == 1
    assert dworld.gh.has("pr", "create")
    assert ship.load_state(dworld.repo)["phase"] == "land"
    [(_, env_)] = [x for x in dworld.events if x[0] == "ci"]
    assert env_["PR_BODY"].count("Docs: none, an internal change of the runner") == 1     # local CI sees what CI will see


def test_ship_pr_run_twice_with_the_option_still_holds_the_line_once_ac_289_5(dworld):  # AC-289.5
    dworld.change("scripts/x.py", "docs/specs/289-x/spec.md")
    assert dworld.pr("--docs-none", "internal") == 0
    dworld.gh.open = [{"number": 7, "url": PR_URL, "title": SHIP_TITLE, "labels": []}]
    dworld.body.write_text(BODY)                       # the first run moved the body file to .git/PR_BODY.md
    assert dworld.pr("--docs-none", "internal") == 0
    assert [x for x in dworld.events if x[0] == "ci"][-1][1]["PR_BODY"].count("Docs: none, internal") == 1


@pytest.mark.parametrize("reason", ["", "<reason>"])
def test_ship_pr_refuses_an_empty_or_placeholder_reason_ac_289_5(dworld, reason):  # AC-289.5
    dworld.change("scripts/x.py", "docs/specs/289-x/spec.md")
    with pytest.raises(core.PlatformError) as e:
        dworld.pr("--docs-none", reason)
    assert type(e.value).__name__ == "DocsRefused" and "--docs-none needs a reason" in str(e.value)
    assert not dworld.events and not dworld.gh.has("pr", "create")


def test_ship_pr_passes_with_a_reader_page_in_the_diff_ac_289_5(dworld):  # AC-289.5
    dworld.change("scripts/x.py", "docs/specs/289-x/spec.md")
    with pytest.raises(core.PlatformError):                            # the sentinel: without the page it is refused
        dworld.pr()
    dworld.change("docs/guide.md")
    assert dworld.pr() == 0


def test_ship_pr_ignores_the_no_spec_label_for_the_docs_rule_ac_289_5(dworld):  # AC-289.5
    dworld.change("scripts/x.py")
    with pytest.raises(core.PlatformError) as e:
        dworld.pr("--no-spec")
    assert type(e.value).__name__ == "DocsRefused"


def test_the_ship_command_names_docs_none_for_a_docs_refusal_ac_289_5():  # AC-289.5
    path = ROOT / "plugins" / "component" / "commands" / "ship.md"
    text = path.read_text()
    phase = text.split("## Phase `pr`", 1)[1].split("\n## ", 1)[0]
    assert "--docs-none" in phase and "--no-spec" in phase and "docs:" in phase
    assert abs(phase.index("--docs-none") - phase.index("--no-spec")) < 400            # the clause sits next to --no-spec
    old = subprocess.run(["git", "show", "main:plugins/component/commands/ship.md"], cwd=ROOT, capture_output=True)
    assert old.returncode == 0, old.stderr
    assert len(path.read_bytes()) <= len(old.stdout)                                    # rule 6 of docs/rules/README.md

def test_the_changelog_names_the_docs_gate_and_the_option_ac_289_5():  # AC-289.5
    assert changelog_entry("--docs-none", fragment="289-*.md")


# ---------------- helpers: a platform-shaped git repo ----------------

def platform_repo(path):
    r = path / "platform"
    (r / ".claude-plugin").mkdir(parents=True)
    (r / "plugins/svc/.claude-plugin").mkdir(parents=True)
    (r / "docs/changelog.d").mkdir(parents=True)
    (r / "site/scripts").mkdir(parents=True)
    (r / "scripts").mkdir(exist_ok=True)
    (r / ".claude-plugin/marketplace.json").write_text(json.dumps({"plugins": [{"name": "svc", "version": "1.0.0"}]}))
    (r / "plugins/svc/.claude-plugin/plugin.json").write_text(json.dumps({"name": "svc", "version": "1.0.0"}))
    (r / "docs/changelog.d/README.md").write_text("fragments\n")
    (r / "site/scripts/sync-docs.mjs").write_text(SYNC)
    (r / "docs/guide.md").write_text("# Guide\n")
    (r / "README.md").write_text("# Readme\n")
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "t")
    git(r, "config", "user.email", "t@t")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-s", "-m", "base")
    git(r, "checkout", "-q", "-b", "feature/x")
    return r


def commit(repo, path, text="x\n"):
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-s", "-m", f"change {path}")


def check(repo, title=FEAT, body=""):
    return house_rules.check(repo, title=title, body=body, labels=[], base="main", fix=False, rules=house_rules.RULES)
